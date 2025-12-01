"""
Interfaz Streamlit para el Generador de Texto v2.0
===================================================
Soporta:
- Carga de múltiples archivos (WhatsApp .txt y Messenger .json)
- Detección automática de formato
- Generación de texto con Markov avanzado
"""

import streamlit as st
import re
import json
import random
import unicodedata
import os
from collections import Counter, defaultdict, deque
from typing import List, Dict, Tuple, Optional, Set
import math
from pathlib import Path
import tempfile


# ============================================================
# IMPORTAR EL MÓDULO PRINCIPAL (o incluir las clases aquí)
# ============================================================

# Importar desde generador_texto_v2.py si está disponible
try:
    from generador_texto_v2 import (
        LimpiadorTexto, CargadorMultiformato, Tokenizador,
        ModeloMarkovAvanzado, GeneradorPersonalidad, ComparadorPersonalidades
    )
except ImportError:
    # Si no está disponible, definir las clases aquí (versión simplificada)
    
    class LimpiadorTexto:
        REEMPLAZOS_ENCODING = {"\xc3\xa1": "a", "\xc3\xa9": "e", "\xc3\xad": "i"}
        EMOTICONES = [
            (r'\b[Xx][Dd]+\b', ' xd '),
            (r'[:;][\'"]?[\-~]?[)]+', ' :) '),
            (r'[:;][\'"]?[\-~]?[(]+', ' :( '),
        ]
        PATRONES_LIMPIEZA = [
            (r'http[s]?://\S+', ''),
            (r'www\.\S+', ''),
        ]
        EMOJI_PATTERN = re.compile(
            "[\U0001F600-\U0001F64F\U0001F300-\U0001F5FF\U0001F680-\U0001F6FF]+",
            flags=re.UNICODE
        )
        
        @classmethod
        def corregir_encoding(cls, texto):
            if not isinstance(texto, str):
                return ""
            tiene_mojibake = any(seq in texto for seq in ['Ã', 'Â', 'â€'])
            if tiene_mojibake:
                try:
                    texto_bytes = texto.encode('latin-1', errors='ignore')
                    texto = texto_bytes.decode('utf-8', errors='ignore')
                except:
                    pass
            return unicodedata.normalize("NFC", texto)
        
        @classmethod
        def eliminar_emojis(cls, texto):
            return cls.EMOJI_PATTERN.sub(' ', texto)
        
        @classmethod
        def limpiar(cls, texto, mantener_emoticones=True, mantener_emojis=False):
            if not texto:
                return ""
            texto = cls.corregir_encoding(texto)
            for patron, reemplazo in cls.PATRONES_LIMPIEZA:
                texto = re.sub(patron, reemplazo, texto)
            if not mantener_emojis:
                texto = cls.eliminar_emojis(texto)
            texto = re.sub(r'\s+', ' ', texto)
            return texto.strip()

    class CargadorMultiformato:
        PATRON_WHATSAPP = re.compile(
            r'^\[?\d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{2,4},?\s+\d{1,2}:\d{2}'
        )
        
        @classmethod
        def detectar_formato(cls, ruta):
            extension = Path(ruta).suffix.lower()
            if extension == '.json':
                return 'messenger'
            elif extension == '.txt':
                return 'whatsapp'
            elif extension == '.csv':
                return 'csv'
            return 'desconocido'
        
        @classmethod
        def cargar_whatsapp(cls, ruta, nombre_persona=None):
            mensajes = []
            try:
                with open(ruta, 'r', encoding='utf-8', errors='replace') as f:
                    for linea in f:
                        if 'Multimedia omitido' in linea:
                            continue
                        if ':' in linea:
                            partes = linea.split(':', 2)
                            if len(partes) >= 3:
                                remitente = partes[1].strip()
                                mensaje = partes[2].strip()
                                if nombre_persona and nombre_persona.lower() not in remitente.lower():
                                    continue
                                mensaje_limpio = LimpiadorTexto.limpiar(mensaje)
                                if mensaje_limpio and len(mensaje_limpio) > 1:
                                    mensajes.append(mensaje_limpio)
            except Exception as e:
                st.error(f"Error leyendo archivo: {e}")
            return mensajes
        
        @classmethod
        def cargar_messenger(cls, ruta, nombre_persona=None):
            mensajes = []
            try:
                with open(ruta, 'r', encoding='utf-8', errors='replace') as f:
                    data = json.load(f)
                for mensaje in data.get("messages", []):
                    sender = mensaje.get("sender_name", "")
                    content = mensaje.get("content", "")
                    if not content:
                        continue
                    if nombre_persona and nombre_persona.lower() not in sender.lower():
                        continue
                    mensaje_limpio = LimpiadorTexto.limpiar(content)
                    if mensaje_limpio and len(mensaje_limpio) > 1:
                        mensajes.append(mensaje_limpio)
            except Exception as e:
                st.error(f"Error leyendo JSON: {e}")
            return mensajes
        
        @classmethod
        def cargar_archivo(cls, ruta, nombre_persona=None):
            formato = cls.detectar_formato(ruta)
            if formato == 'whatsapp':
                return cls.cargar_whatsapp(ruta, nombre_persona)
            elif formato == 'messenger':
                return cls.cargar_messenger(ruta, nombre_persona)
            return []

    class Tokenizador:
        INICIO = '<s>'
        FIN = '</s>'
        PATRON_TOKEN = re.compile(r"[a-záéíóúüñA-ZÁÉÍÓÚÜÑ]+|[.,;:!?¿¡\-]", re.UNICODE)
        PATRON_PALABRA = re.compile(r"[a-záéíóúüñA-ZÁÉÍÓÚÜÑ]+", re.UNICODE)
        
        # Tokens a ignorar en estadísticas
        TOKENS_IGNORAR = {
            '.', ',', ';', ':', '!', '?', '¿', '¡', '-', '..', '...', 
            ':v', ':)', ':(', ':p', ':d', ':o', ':s', ':u', '<3',
            'xd', 'xdd', 'xddd', 'xdddd', 'v', 'd', 'p', 'o', 's', 'u',
            'jaja', 'jajaja', 'jajajaja', 'ja', 'jejeje', 'jeje',
            'si', 'no', 'ya', 'ok', 'ah', 'oh', 'eh', 'uy', 'ay'
        }
        
        @classmethod
        def tokenizar(cls, texto):
            return cls.PATRON_TOKEN.findall(texto.lower())
        
        @classmethod
        def tokenizar_palabras(cls, texto):
            """Solo palabras, sin puntuación ni emoticones."""
            tokens = cls.PATRON_PALABRA.findall(texto.lower())
            return [t for t in tokens if t not in cls.TOKENS_IGNORAR and len(t) > 1]
        
        @classmethod
        def dividir_oraciones(cls, texto):
            texto = re.sub(r'([.!?¿¡])\s+', r'\1<SPLIT>', texto)
            oraciones = texto.split('<SPLIT>')
            return [o.strip() for o in oraciones if o.strip()]
        
        @classmethod
        def preparar_oracion(cls, tokens, n=2):
            inicios = [cls.INICIO] * (n - 1)
            return inicios + tokens + [cls.FIN]

    class ModeloMarkovAvanzado:
        def __init__(self, orden_max=3, suavizado=0.75):
            self.orden_max = orden_max
            self.suavizado = suavizado
            self.ngram_counts = {i: Counter() for i in range(1, orden_max + 1)}
            self.context_counts = {i: Counter() for i in range(1, orden_max + 1)}
            self.vocab = set()
            self.total_tokens = 0
            self.total_oraciones = 0
        
        def entrenar(self, corpus, verbose=True):
            for mensaje in corpus:
                oraciones = Tokenizador.dividir_oraciones(mensaje)
                for oracion in oraciones:
                    tokens = Tokenizador.tokenizar(oracion)
                    if not tokens:
                        continue
                    self.vocab.update(tokens)
                    self.total_tokens += len(tokens)
                    self.total_oraciones += 1
                    tokens_prep = Tokenizador.preparar_oracion(tokens, self.orden_max)
                    for n in range(1, self.orden_max + 1):
                        for i in range(len(tokens_prep) - n + 1):
                            if n == 1:
                                self.ngram_counts[1][tokens_prep[i]] += 1
                            else:
                                contexto = tuple(tokens_prep[i:i + n - 1])
                                palabra = tokens_prep[i + n - 1]
                                self.ngram_counts[n][(contexto, palabra)] += 1
                                self.context_counts[n][contexto] += 1
            self.vocab.add(Tokenizador.FIN)
        
        def siguiente_palabra(self, contexto, temperatura=1.0, modo='muestreo'):
            orden = min(len(contexto) + 1, self.orden_max)
            if orden == 1:
                candidatos = dict(self.ngram_counts[1])
            else:
                ctx = tuple(contexto[-(orden-1):])
                candidatos = {}
                for (c, palabra), count in self.ngram_counts[orden].items():
                    if c == ctx:
                        candidatos[palabra] = count
                if not candidatos and orden > 1:
                    return self.siguiente_palabra(contexto[:-1] if contexto else [], temperatura, modo)
            if not candidatos:
                return Tokenizador.FIN
            palabras = list(candidatos.keys())
            counts = list(candidatos.values())
            total = sum(counts)
            probs = [c / total for c in counts]
            if modo == 'greedy':
                return palabras[probs.index(max(probs))]
            if temperatura != 1.0:
                probs = [p ** (1.0 / temperatura) for p in probs]
                total = sum(probs)
                probs = [p / total for p in probs]
            return random.choices(palabras, weights=probs, k=1)[0]
        
        def generar(self, inicio=None, max_palabras=30, temperatura=0.8, 
                    evitar_repeticion=True, **kwargs):
            """Genera texto con control de repeticiones mejorado."""
            if inicio:
                tokens_inicio = Tokenizador.tokenizar(inicio)
                palabras = list(tokens_inicio)
                contexto = [Tokenizador.INICIO] * (self.orden_max - 1) + tokens_inicio
            else:
                palabras = []
                contexto = [Tokenizador.INICIO] * (self.orden_max - 1)
            
            # Ventana deslizante para evitar repeticiones
            palabras_recientes = deque(palabras[-5:], maxlen=5) if evitar_repeticion else None
            intentos_max = 3
            
            for _ in range(max_palabras):
                siguiente = None
                temp_actual = temperatura
                
                for _intento in range(intentos_max):
                    candidato = self.siguiente_palabra(contexto[-(self.orden_max - 1):], temp_actual)
                    
                    if candidato == Tokenizador.FIN:
                        if palabras:
                            siguiente = candidato
                        break
                    
                    if not evitar_repeticion or palabras_recientes is None or candidato not in palabras_recientes:
                        siguiente = candidato
                        break
                    
                    temp_actual *= 1.2
                
                if siguiente is None or siguiente == Tokenizador.FIN:
                    break
                
                palabras.append(siguiente)
                contexto.append(siguiente)
                
                if evitar_repeticion and palabras_recientes is not None:
                    palabras_recientes.append(siguiente)
            
            return ' '.join(palabras)
        
        def predecir(self, texto, top_k=5):
            tokens = Tokenizador.tokenizar(texto)
            orden = min(len(tokens) + 1, self.orden_max)
            if orden == 1:
                candidatos = dict(self.ngram_counts[1])
            else:
                ctx = tuple(tokens[-(orden-1):])
                candidatos = {}
                for (c, palabra), count in self.ngram_counts[orden].items():
                    if c == ctx:
                        candidatos[palabra] = count
            if not candidatos:
                return []
            total = sum(candidatos.values())
            resultados = [(p, c/total) for p, c in candidatos.items()]
            resultados.sort(key=lambda x: x[1], reverse=True)
            return resultados[:top_k]
        
        def probabilidad_backoff(self, palabra, contexto):
            """Calcula probabilidad con backoff entre órdenes."""
            for n in range(min(len(contexto) + 1, self.orden_max), 0, -1):
                if n == 1:
                    count = self.ngram_counts[1].get(palabra, 0)
                    if count > 0:
                        return count / self.total_tokens
                else:
                    ctx = tuple(contexto[-(n-1):])
                    count = self.ngram_counts[n].get((ctx, palabra), 0)
                    ctx_count = self.context_counts[n].get(ctx, 0)
                    if ctx_count > 0:
                        return count / ctx_count
            return 1 / (len(self.vocab) + 1)
        
        def probabilidad_oracion(self, texto):
            """Calcula log-probabilidad de una oración."""
            import math
            tokens = Tokenizador.tokenizar(texto)
            if not tokens:
                return float('-inf')
            tokens_prep = Tokenizador.preparar_oracion(tokens, self.orden_max)
            log_prob = 0.0
            for i in range(self.orden_max - 1, len(tokens_prep)):
                contexto = tokens_prep[max(0, i - self.orden_max + 1):i]
                palabra = tokens_prep[i]
                prob = self.probabilidad_backoff(palabra, contexto)
                if prob > 0:
                    log_prob += math.log(prob)
                else:
                    log_prob += float('-inf')
            return log_prob
        
        def perplejidad(self, texto):
            """Calcula perplejidad del texto (menor = más coherente)."""
            import math
            tokens = Tokenizador.tokenizar(texto)
            if not tokens:
                return float('inf')
            log_prob = self.probabilidad_oracion(texto)
            if log_prob == float('-inf'):
                return float('inf')
            return math.exp(-log_prob / (len(tokens) + 1))

    class GeneradorPersonalidad:
        def __init__(self, nombre="Usuario"):
            self.nombre = nombre
            self.modelo = None
            self.corpus = []
            self.estadisticas = {}
        
        def cargar_lista(self, mensajes):
            self.corpus = [LimpiadorTexto.limpiar(m) for m in mensajes if m.strip()]
            self.corpus = [m for m in self.corpus if m]
            return self
        
        def entrenar(self, orden_max=3, verbose=True):
            if not self.corpus:
                raise ValueError("No hay corpus cargado")
            self.modelo = ModeloMarkovAvanzado(orden_max=orden_max)
            self.modelo.entrenar(self.corpus, verbose=verbose)
            self._calcular_estadisticas()
            return self
        
        def _calcular_estadisticas(self):
            todas_palabras = []
            longitudes = []
            for mensaje in self.corpus:
                # Usar tokenizar_palabras para excluir puntuación y emoticones
                tokens = Tokenizador.tokenizar_palabras(mensaje)
                todas_palabras.extend(tokens)
                longitudes.append(len(tokens))
            freq = Counter(todas_palabras)
            self.estadisticas = {
                'total_mensajes': len(self.corpus),
                'total_palabras': len(todas_palabras),
                'vocabulario_unico': len(freq),
                'palabras_frecuentes': freq.most_common(20),
                'longitud_promedio': sum(longitudes) / len(longitudes) if longitudes else 0,
            }
        
        def generar(self, inicio=None, max_palabras=30, temperatura=0.8, **kwargs):
            if not self.modelo:
                raise ValueError("Modelo no entrenado")
            return self.modelo.generar(inicio=inicio, max_palabras=max_palabras, temperatura=temperatura, **kwargs)
        
        def generar_best_of(self, n_candidatos=10, **kwargs):
            """
            Genera múltiples candidatos y selecciona el más coherente.
            Utiliza log-probabilidad para ranking.
            """
            if not self.modelo:
                raise ValueError("Modelo no entrenado")
            
            candidatos = []
            for _ in range(max(1, n_candidatos)):
                texto = self.generar(**kwargs)
                if texto:
                    log_p = self.modelo.probabilidad_oracion(texto)
                    candidatos.append({"texto": texto, "log_probabilidad": log_p})
            
            if not candidatos:
                return ""
            
            mejor = max(candidatos, key=lambda c: c["log_probabilidad"])
            return mejor["texto"]
        
        def predecir(self, texto, top_k=5):
            if not self.modelo:
                raise ValueError("Modelo no entrenado")
            return self.modelo.predecir(texto, top_k)


# ============================================================
# CONFIGURACIÓN DE STREAMLIT
# ============================================================

st.set_page_config(
    page_title="Generador de Texto v2.0",
    page_icon="🤖",
    layout="wide"
)

st.title("🤖 Generador de Texto - Imitador de Personalidad v2.0")
st.markdown("*Soporta WhatsApp (.txt) y Messenger (.json) con detección automática*")

# Estado de sesión
if 'generadores' not in st.session_state:
    st.session_state.generadores = {}
if 'corpus_actual' not in st.session_state:
    st.session_state.corpus_actual = []
if 'archivos_cargados' not in st.session_state:
    st.session_state.archivos_cargados = []


# ============================================================
# TABS
# ============================================================

tab1, tab2, tab3, tab4 = st.tabs([
    "📤 Cargar Archivos",
    "🎯 Entrenar",
    "✨ Generar",
    "🔮 Predecir"
])


# ============================================================
# TAB 1: CARGAR ARCHIVOS
# ============================================================

with tab1:
    st.header("📤 Cargar Archivos de Chat")
    
    col1, col2 = st.columns(2)
    
    with col1:
        st.subheader("Cargar archivos")
        uploaded_files = st.file_uploader(
            "Arrastra archivos WhatsApp (.txt) o Messenger (.json)",
            type=['txt', 'json', 'csv'],
            accept_multiple_files=True
        )
        
        nombre_persona = st.text_input(
            "Filtrar por nombre de persona (opcional)",
            placeholder="Ej: Arturo"
        )
    
    with col2:
        st.subheader("O ingresa texto manual")
        texto_manual = st.text_area(
            "Mensajes (uno por línea)",
            height=200,
            placeholder="Escribe mensajes de ejemplo aquí..."
        )
    
    if st.button("📥 Procesar archivos", type="primary"):
        mensajes_totales = []
        
        # Procesar archivos subidos
        if uploaded_files:
            for uploaded_file in uploaded_files:
                # Guardar archivo temporal
                with tempfile.NamedTemporaryFile(delete=False, suffix=uploaded_file.name) as tmp:
                    tmp.write(uploaded_file.getvalue())
                    tmp_path = tmp.name
                
                # Detectar formato y cargar
                formato = CargadorMultiformato.detectar_formato(tmp_path)
                st.info(f"📄 {uploaded_file.name} → Formato: {formato}")
                
                if formato == 'whatsapp':
                    mensajes = CargadorMultiformato.cargar_whatsapp(
                        tmp_path, 
                        nombre_persona if nombre_persona else None
                    )
                elif formato == 'messenger':
                    mensajes = CargadorMultiformato.cargar_messenger(
                        tmp_path,
                        nombre_persona if nombre_persona else None
                    )
                else:
                    # Cargar como texto plano
                    with open(tmp_path, 'r', encoding='utf-8', errors='replace') as f:
                        mensajes = [LimpiadorTexto.limpiar(l) for l in f.readlines()]
                        mensajes = [m for m in mensajes if m and len(m) > 1]
                
                st.success(f"✓ {len(mensajes)} mensajes extraídos")
                mensajes_totales.extend(mensajes)
                
                # Limpiar archivo temporal
                os.unlink(tmp_path)
        
        # Procesar texto manual
        if texto_manual:
            lineas = [l.strip() for l in texto_manual.split('\n') if l.strip()]
            mensajes_limpios = [LimpiadorTexto.limpiar(l) for l in lineas]
            mensajes_limpios = [m for m in mensajes_limpios if m]
            mensajes_totales.extend(mensajes_limpios)
            st.success(f"✓ {len(mensajes_limpios)} mensajes del texto manual")
        
        if mensajes_totales:
            st.session_state.corpus_actual = mensajes_totales
            st.success(f"📊 **Total: {len(mensajes_totales)} mensajes listos para entrenar**")
            
            with st.expander("Ver primeros 10 mensajes"):
                for i, msg in enumerate(mensajes_totales[:10]):
                    st.write(f"{i+1}. {msg[:100]}{'...' if len(msg) > 100 else ''}")
        else:
            st.warning("No se encontraron mensajes para procesar")


# ============================================================
# TAB 2: ENTRENAR
# ============================================================

with tab2:
    st.header("🎯 Entrenar Modelo")
    
    if not st.session_state.corpus_actual:
        st.warning("⚠️ Primero carga archivos en la pestaña 'Cargar Archivos'")
    else:
        st.info(f"📝 Corpus actual: {len(st.session_state.corpus_actual)} mensajes")
        
        col1, col2 = st.columns(2)
        
        with col1:
            nombre_modelo = st.text_input("Nombre del modelo", value="MiModelo")
            orden_max = st.slider(
                "Orden máximo de n-gramas",
                min_value=2,
                max_value=5,
                value=3,
                help="2=bigramas, 3=trigramas, etc."
            )
        
        if st.button("🚀 Entrenar Modelo", type="primary"):
            with st.spinner("Entrenando modelo..."):
                gen = GeneradorPersonalidad(nombre_modelo)
                gen.cargar_lista(st.session_state.corpus_actual)
                gen.entrenar(orden_max=orden_max)
                st.session_state.generadores[nombre_modelo] = gen
            
            st.success(f"✅ Modelo '{nombre_modelo}' entrenado!")
            
            # Estadísticas
            st.subheader("📊 Estadísticas")
            stats = gen.estadisticas
            
            c1, c2, c3 = st.columns(3)
            c1.metric("Mensajes", stats['total_mensajes'])
            c2.metric("Palabras", stats['total_palabras'])
            c3.metric("Vocabulario", stats['vocabulario_unico'])
            
            st.write(f"**Longitud promedio:** {stats['longitud_promedio']:.1f} palabras")
            
            # Palabras frecuentes
            st.subheader("🔤 Palabras más frecuentes")
            freq_data = {
                "Palabra": [p for p, _ in stats['palabras_frecuentes'][:10]],
                "Frecuencia": [f for _, f in stats['palabras_frecuentes'][:10]]
            }
            st.bar_chart(freq_data, x="Palabra", y="Frecuencia")
        
        # Mostrar modelos existentes
        if st.session_state.generadores:
            st.subheader("📦 Modelos entrenados")
            for nombre in st.session_state.generadores:
                st.write(f"• {nombre}")


# ============================================================
# TAB 3: GENERAR
# ============================================================

with tab3:
    st.header("✨ Generar Texto")
    
    if not st.session_state.generadores:
        st.warning("⚠️ Primero entrena un modelo")
    else:
        col1, col2 = st.columns(2)
        
        with col1:
            modelo_sel = st.selectbox(
                "Modelo",
                options=list(st.session_state.generadores.keys())
            )
            
            temperatura = st.slider(
                "Temperatura",
                min_value=0.1,
                max_value=2.0,
                value=0.7,
                step=0.1,
                help="< 0.7 = conservador | > 1.0 = creativo/caótico"
            )
        
        with col2:
            max_palabras = st.slider(
                "Máximo de palabras",
                min_value=5,
                max_value=100,
                value=25
            )
            
            num_generaciones = st.number_input(
                "Número de textos a generar",
                min_value=1,
                max_value=20,
                value=5
            )
        
        # Opciones avanzadas
        with st.expander("⚙️ Opciones avanzadas"):
            col_a, col_b = st.columns(2)
            
            with col_a:
                modo_generacion = st.radio(
                    "Modo de generación",
                    options=["Rápido", "Best-of-N (más coherente)"],
                    help="Best-of-N genera varios candidatos internamente y selecciona el más coherente según el modelo."
                )
            
            with col_b:
                n_candidatos = st.slider(
                    "Candidatos para Best-of-N",
                    min_value=3,
                    max_value=20,
                    value=10,
                    help="Solo aplica en modo Best-of-N. Mayor N = mejor calidad pero más lento."
                )
        
        inicio = st.text_input(
            "Texto inicial (opcional)",
            placeholder="Escribe palabras para comenzar la generación..."
        )
        
        if st.button("✨ Generar", type="primary"):
            gen = st.session_state.generadores[modelo_sel]
            
            st.subheader("📝 Texto generado")
            
            usar_best_of = modo_generacion.startswith("Best-of-N")
            
            with st.spinner("Generando..." if not usar_best_of else f"Evaluando {n_candidatos} candidatos por texto..."):
                for i in range(num_generaciones):
                    if usar_best_of:
                        texto = gen.generar_best_of(
                            n_candidatos=n_candidatos,
                            inicio=inicio if inicio else None,
                            max_palabras=max_palabras,
                            temperatura=temperatura
                        )
                    else:
                        texto = gen.generar(
                            inicio=inicio if inicio else None,
                            max_palabras=max_palabras,
                            temperatura=temperatura
                        )
                    
                    st.write(f"**{i+1}.** {texto}")


# ============================================================
# TAB 4: PREDECIR
# ============================================================

with tab4:
    st.header("🔮 Predicción de Siguiente Palabra")
    
    if not st.session_state.generadores:
        st.warning("⚠️ Primero entrena un modelo")
    else:
        col1, col2 = st.columns(2)
        
        with col1:
            modelo_pred = st.selectbox(
                "Modelo",
                options=list(st.session_state.generadores.keys()),
                key="pred_model"
            )
        
        with col2:
            top_k = st.slider("Top K predicciones", 1, 10, 5)
        
        contexto = st.text_input(
            "Escribe el contexto",
            placeholder="Escribe una o más palabras...",
            key="pred_context"
        )
        
        if contexto:
            gen = st.session_state.generadores[modelo_pred]
            predicciones = gen.predecir(contexto, top_k=top_k)
            
            if predicciones:
                st.subheader(f"Predicciones para: '{contexto}'")
                for palabra, prob in predicciones:
                    col1, col2 = st.columns([3, 1])
                    col1.write(f"**{palabra}**")
                    col2.progress(min(prob * 5, 1.0))
                    col2.caption(f"{prob:.3f}")
            else:
                st.info("No hay predicciones disponibles para este contexto")


# ============================================================
# FOOTER
# ============================================================

st.markdown("---")
st.markdown("""
<div style='text-align: center; color: gray;'>
    <p>Generador de Texto v2.0 | Markov Avanzado con Backoff</p>
    <p>Soporta WhatsApp (.txt) y Messenger (.json)</p>
</div>
""", unsafe_allow_html=True)
