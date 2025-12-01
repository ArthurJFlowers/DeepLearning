"""
Generador de Texto Avanzado - Imitador de Personalidad v2.0
============================================================
Características:
- Soporte para múltiples archivos (WhatsApp .txt y Messenger .json)
- Detección automática del formato
- Limpieza robusta de texto (basada en ProyectoDeepLearning)
- Generación con Markov avanzado + backoff
- Tokens de inicio/fin de oración
- Sin dependencias pesadas (solo librería estándar + regex)

Autor: Basado en el trabajo de PLN de Arturo & Armando
"""

import re
import json
import random
import unicodedata
import os
from collections import Counter, defaultdict, deque
from typing import List, Dict, Tuple, Optional, Set
import math
from pathlib import Path


# ============================================================
# MÓDULO DE LIMPIEZA Y PREPROCESAMIENTO
# ============================================================

class LimpiadorTexto:
    """
    Limpiador de texto robusto para español.
    Maneja encoding corrupto, emojis, emoticones, URLs, etc.
    """
    
    # Reemplazos para caracteres corruptos (encoding mojibake)
    REEMPLAZOS_ENCODING = {
        "\xc3\xa1": "a", "\xc3\xa9": "e", "\xc3\xad": "i", 
        "\xc3\xb3": "o", "\xc3\xba": "u", "\xc3\xb1": "n",
        "\xc2": "", "\xc3": "",  # Caracteres de control
    }
    
    # Patrones de emoticones de texto a normalizar
    EMOTICONES = [
        (r'\b[Xx][Dd]+\b', ' xd '),           # XD, xD, xdd, etc.
        (r'[:;][\'"]?[\-~]?[)]+', ' :) '),    # :) ;) :-)
        (r'[:;][\'"]?[\-~]?[(]+', ' :( '),    # :( ;( :-(
        (r'[:;][\'"]?[\-~]?[pP]+', ' :p '),   # :p :P :-p
        (r'[:;][\'"]?[\-~]?[dD]+', ' :D '),   # :D ;D :-D
        (r'[:;][\'"]?[\-~]?[oO0]+', ' :o '),  # :o :O :0
        (r'[:;][\'"]?[\-~]?[vV]+', ' :v '),   # :v :-v
        (r'[:;][\'"]?[\-~]?[uU]+', ' :u '),   # :u :-u
        (r'[:;][\'"]?[\-~]?[sS]+', ' :s '),   # :s :-s
        (r'<3+', ' <3 '),                      # <3 <33
        (r'\bxd+\b', ' xd '),                  # xd xdd xddd (case insensitive via pattern)
    ]
    
    # Patrones para limpieza general
    PATRONES_LIMPIEZA = [
        (r'http[s]?://\S+', ''),               # URLs
        (r'www\.\S+', ''),                     # URLs sin http
        (r'@\w+', ''),                         # Menciones
        (r'#\w+', ''),                         # Hashtags (opcional, puedes mantenerlos)
        (r'\[.*?\]', ''),                      # Contenido entre corchetes [foto] [sticker]
        (r'<.*?>', ''),                        # Tags HTML
    ]
    
    # Rango de emojis Unicode para eliminar
    EMOJI_PATTERN = re.compile(
        "["
        "\U0001F600-\U0001F64F"  # emoticons
        "\U0001F300-\U0001F5FF"  # symbols & pictographs
        "\U0001F680-\U0001F6FF"  # transport & map symbols
        "\U0001F1E0-\U0001F1FF"  # flags
        "\U00002702-\U000027B0"  # dingbats
        "\U0001F900-\U0001F9FF"  # supplemental symbols
        "\U0001FA00-\U0001FA6F"  # chess symbols
        "\U0001FA70-\U0001FAFF"  # symbols and pictographs extended-a
        "\U00002600-\U000026FF"  # misc symbols
        "]+", 
        flags=re.UNICODE
    )
    
    @classmethod
    def corregir_encoding(cls, texto: str) -> str:
        """Corrige problemas de encoding (mojibake) solo cuando es necesario."""
        if not isinstance(texto, str):
            return ""
        
        # Solo intentar corregir si detectamos posible mojibake
        # Indicadores de mojibake: secuencias como Ã¡, Ã©, etc.
        tiene_mojibake = any(seq in texto for seq in ['Ã', 'Â', 'â€'])
        
        if tiene_mojibake:
            try:
                # Intentar corregir encoding corrupto
                texto_bytes = texto.encode('latin-1', errors='ignore')
                texto_corregido = texto_bytes.decode('utf-8', errors='ignore')
                # Solo usar si parece razonable
                if texto_corregido and len(texto_corregido) >= len(texto) * 0.5:
                    texto = texto_corregido
            except (UnicodeDecodeError, UnicodeEncodeError):
                pass
            
            # Aplicar reemplazos manuales
            for corrupto, corregido in cls.REEMPLAZOS_ENCODING.items():
                texto = texto.replace(corrupto, corregido)
        
        # Normalizar Unicode - usar NFC para preservar caracteres compuestos
        texto = unicodedata.normalize("NFC", texto)
        
        return texto
    
    @classmethod
    def eliminar_emojis(cls, texto: str) -> str:
        """Elimina emojis Unicode."""
        return cls.EMOJI_PATTERN.sub(' ', texto)
    
    @classmethod
    def normalizar_emoticones(cls, texto: str) -> str:
        """Normaliza emoticones de texto."""
        for patron, reemplazo in cls.EMOTICONES:
            texto = re.sub(patron, reemplazo, texto, flags=re.IGNORECASE)
        return texto
    
    @classmethod
    def limpiar_basico(cls, texto: str) -> str:
        """Aplica limpieza básica."""
        for patron, reemplazo in cls.PATRONES_LIMPIEZA:
            texto = re.sub(patron, reemplazo, texto)
        return texto
    
    @classmethod
    def normalizar_puntuacion(cls, texto: str) -> str:
        """Normaliza signos de puntuación repetidos."""
        texto = re.sub(r'\.{2,}', '...', texto)  # ... normalizado
        texto = re.sub(r'\?{2,}', '?', texto)    # ??? -> ?
        texto = re.sub(r'!{2,}', '!', texto)     # !!! -> !
        texto = re.sub(r',{2,}', ',', texto)     # ,,, -> ,
        return texto
    
    @classmethod
    def normalizar_espacios(cls, texto: str) -> str:
        """Normaliza espacios múltiples."""
        texto = re.sub(r'\s+', ' ', texto)
        return texto.strip()
    
    @classmethod
    def limpiar(cls, texto: str, mantener_emoticones: bool = True, 
                mantener_emojis: bool = False) -> str:
        """
        Pipeline completo de limpieza.
        
        Args:
            texto: Texto a limpiar
            mantener_emoticones: Si True, normaliza emoticones pero los mantiene
            mantener_emojis: Si True, mantiene emojis Unicode
        """
        if not texto or not isinstance(texto, str):
            return ""
        
        # 1. Corregir encoding
        texto = cls.corregir_encoding(texto)
        
        # 2. Limpieza básica (URLs, menciones, etc.)
        texto = cls.limpiar_basico(texto)
        
        # 3. Manejar emojis
        if not mantener_emojis:
            texto = cls.eliminar_emojis(texto)
        
        # 4. Normalizar emoticones
        if mantener_emoticones:
            texto = cls.normalizar_emoticones(texto)
        else:
            # Eliminar emoticones
            for patron, _ in cls.EMOTICONES:
                texto = re.sub(patron, ' ', texto, flags=re.IGNORECASE)
        
        # 5. Normalizar puntuación
        texto = cls.normalizar_puntuacion(texto)
        
        # 6. Eliminar comillas sueltas
        texto = re.sub(r'[""''"\']', '', texto)
        
        # 7. Normalizar espacios
        texto = cls.normalizar_espacios(texto)
        
        return texto


# ============================================================
# MÓDULO DE CARGA DE DATOS
# ============================================================

class CargadorMultiformato:
    """
    Cargador que detecta automáticamente el formato del archivo
    y extrae mensajes de WhatsApp (.txt) o Messenger (.json).
    """
    
    # Patrón para detectar líneas de WhatsApp
    PATRON_WHATSAPP = re.compile(
        r'^\[?\d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{2,4},?\s+\d{1,2}:\d{2}(?::\d{2})?\s*(?:[aApP]\.?\s*[mM]\.?)?\]?\s*-?\s*'
    )
    
    # Mensaje de cifrado de WhatsApp a ignorar
    MENSAJE_CIFRADO = "Los mensajes y las llamadas están cifrados de extremo a extremo"
    
    @classmethod
    def detectar_formato(cls, ruta: str) -> str:
        """
        Detecta el formato del archivo.
        Returns: 'whatsapp', 'messenger', 'csv', o 'desconocido'
        """
        extension = Path(ruta).suffix.lower()
        
        if extension == '.json':
            return 'messenger'
        elif extension == '.txt':
            # Verificar si parece formato WhatsApp
            try:
                with open(ruta, 'r', encoding='utf-8', errors='ignore') as f:
                    primeras_lineas = [f.readline() for _ in range(5)]
                
                # Buscar patrón de fecha/hora típico de WhatsApp
                for linea in primeras_lineas:
                    if cls.PATRON_WHATSAPP.search(linea):
                        return 'whatsapp'
                    if ':' in linea and '-' in linea:
                        return 'whatsapp'
                
            except Exception:
                pass
            return 'texto_plano'
        elif extension == '.csv':
            return 'csv'
        else:
            return 'desconocido'
    
    @classmethod
    def cargar_whatsapp(cls, ruta: str, nombre_persona: Optional[str] = None) -> List[str]:
        """
        Carga mensajes de un archivo de chat de WhatsApp.
        
        Args:
            ruta: Ruta al archivo .txt
            nombre_persona: Si se especifica, solo extrae mensajes de esa persona
        """
        mensajes = []
        
        try:
            with open(ruta, 'r', encoding='utf-8', errors='replace') as f:
                contenido = f.read()
        except Exception as e:
            print(f"Error leyendo {ruta}: {e}")
            return []
        
        # Dividir por líneas
        lineas = contenido.split('\n')
        mensaje_actual = ""
        remitente_actual = None
        
        for linea in lineas:
            linea = linea.strip()
            if not linea:
                continue
            
            # Ignorar mensajes del sistema
            if 'Multimedia omitido' in linea or cls.MENSAJE_CIFRADO in linea:
                continue
            if 'creó el grupo' in linea or 'añadió' in linea or 'eliminó' in linea:
                continue
            if 'cambió el asunto' in linea or 'cambió la descripción' in linea:
                continue
            
            # Detectar nueva línea de mensaje
            match = cls.PATRON_WHATSAPP.search(linea)
            if match:
                # Guardar mensaje anterior si existe
                if mensaje_actual and remitente_actual:
                    if nombre_persona is None or nombre_persona.lower() in remitente_actual.lower():
                        mensaje_limpio = LimpiadorTexto.limpiar(mensaje_actual)
                        if mensaje_limpio and len(mensaje_limpio) > 1:
                            mensajes.append(mensaje_limpio)
                
                # Extraer nuevo remitente y mensaje
                resto = linea[match.end():].strip()
                
                if ':' in resto:
                    partes = resto.split(':', 1)
                    remitente_actual = partes[0].strip()
                    mensaje_actual = partes[1].strip() if len(partes) > 1 else ""
                else:
                    mensaje_actual = resto
                    remitente_actual = None
            else:
                # Continuación de mensaje multilínea
                mensaje_actual += " " + linea
        
        # Guardar último mensaje
        if mensaje_actual and remitente_actual:
            if nombre_persona is None or nombre_persona.lower() in remitente_actual.lower():
                mensaje_limpio = LimpiadorTexto.limpiar(mensaje_actual)
                if mensaje_limpio and len(mensaje_limpio) > 1:
                    mensajes.append(mensaje_limpio)
        
        return mensajes
    
    @classmethod
    def cargar_messenger(cls, ruta: str, nombre_persona: Optional[str] = None) -> List[str]:
        """
        Carga mensajes de un archivo JSON de Messenger/Facebook.
        """
        mensajes = []
        
        try:
            # Intentar diferentes encodings
            for encoding in ['utf-8', 'latin-1', 'iso-8859-1']:
                try:
                    with open(ruta, 'r', encoding=encoding, errors='replace') as f:
                        data = json.load(f)
                    break
                except (json.JSONDecodeError, UnicodeDecodeError):
                    continue
            else:
                print(f"No se pudo decodificar {ruta}")
                return []
                
        except Exception as e:
            print(f"Error leyendo {ruta}: {e}")
            return []
        
        # Extraer mensajes del JSON de Messenger
        for mensaje in data.get("messages", []):
            sender = mensaje.get("sender_name", "")
            content = mensaje.get("content", "")
            
            if not content:
                continue
            
            # Filtrar por persona si se especifica
            if nombre_persona and nombre_persona.lower() not in sender.lower():
                continue
            
            # Limpiar el mensaje
            mensaje_limpio = LimpiadorTexto.limpiar(content)
            
            if mensaje_limpio and len(mensaje_limpio) > 1:
                mensajes.append(mensaje_limpio)
        
        return mensajes
    
    @classmethod
    def cargar_csv(cls, ruta: str, columna: str = 'Mensaje') -> List[str]:
        """Carga mensajes de un archivo CSV."""
        mensajes = []
        
        try:
            with open(ruta, 'r', encoding='utf-8', errors='replace') as f:
                # Leer header
                header = f.readline().strip().split(',')
                
                # Encontrar índice de la columna
                try:
                    idx = header.index(columna)
                except ValueError:
                    idx = 0  # Usar primera columna por defecto
                
                for linea in f:
                    partes = linea.strip().split(',')
                    if len(partes) > idx:
                        mensaje = partes[idx].strip()
                        # Limpiar marcadores ~ y |
                        mensaje = mensaje.strip('~').strip('|').strip()
                        mensaje_limpio = LimpiadorTexto.limpiar(mensaje)
                        if mensaje_limpio and len(mensaje_limpio) > 1:
                            mensajes.append(mensaje_limpio)
                            
        except Exception as e:
            print(f"Error leyendo CSV {ruta}: {e}")
        
        return mensajes
    
    @classmethod
    def cargar_texto_plano(cls, ruta: str) -> List[str]:
        """Carga mensajes de un archivo de texto plano."""
        mensajes = []
        
        try:
            with open(ruta, 'r', encoding='utf-8', errors='replace') as f:
                for linea in f:
                    linea = linea.strip()
                    if linea:
                        mensaje_limpio = LimpiadorTexto.limpiar(linea)
                        if mensaje_limpio and len(mensaje_limpio) > 1:
                            mensajes.append(mensaje_limpio)
        except Exception as e:
            print(f"Error leyendo {ruta}: {e}")
        
        return mensajes
    
    @classmethod
    def cargar_archivo(cls, ruta: str, nombre_persona: Optional[str] = None) -> List[str]:
        """
        Carga mensajes de cualquier archivo soportado.
        Detecta automáticamente el formato.
        """
        formato = cls.detectar_formato(ruta)
        print(f"  📄 {Path(ruta).name} → Formato detectado: {formato}")
        
        if formato == 'whatsapp':
            return cls.cargar_whatsapp(ruta, nombre_persona)
        elif formato == 'messenger':
            return cls.cargar_messenger(ruta, nombre_persona)
        elif formato == 'csv':
            return cls.cargar_csv(ruta)
        elif formato == 'texto_plano':
            return cls.cargar_texto_plano(ruta)
        else:
            print(f"  ⚠️ Formato no reconocido: {ruta}")
            return []
    
    @classmethod
    def cargar_multiples(cls, rutas: List[str], nombre_persona: Optional[str] = None) -> List[str]:
        """
        Carga y combina mensajes de múltiples archivos.
        """
        todos_mensajes = []
        
        print(f"\n{'='*50}")
        print(f"Cargando {len(rutas)} archivo(s)...")
        print(f"{'='*50}")
        
        for ruta in rutas:
            mensajes = cls.cargar_archivo(ruta, nombre_persona)
            print(f"  ✓ {len(mensajes)} mensajes extraídos")
            todos_mensajes.extend(mensajes)
        
        print(f"\n📊 Total: {len(todos_mensajes)} mensajes combinados")
        return todos_mensajes


# ============================================================
# MÓDULO DE TOKENIZACIÓN
# ============================================================

class Tokenizador:
    """
    Tokenizador para español con soporte para inicio/fin de oración.
    """
    
    # Tokens especiales
    INICIO = '<s>'
    FIN = '</s>'
    
    # Patrón para palabras (solo letras)
    PATRON_PALABRA = re.compile(
        r"[a-záéíóúüñA-ZÁÉÍÓÚÜÑ]+",
        re.UNICODE
    )
    
    # Patrón completo (palabras + puntuación para generación)
    PATRON_TOKEN = re.compile(
        r"[a-záéíóúüñA-ZÁÉÍÓÚÜÑ]+|[.,;:!?¿¡]",
        re.UNICODE
    )
    
    # Tokens a ignorar en estadísticas (puntuación, emoticones, etc.)
    TOKENS_IGNORAR = {
        '.', ',', ';', ':', '!', '?', '¿', '¡', '-', '..', '...', 
        ':v', ':)', ':(', ':p', ':d', ':o', ':s', ':u', '<3',
        'xd', 'xdd', 'xddd', 'xdddd', 'v', 'd'
    }
    
    # Abreviaturas que no terminan oración
    ABREVIATURAS = {
        'dr', 'dra', 'sr', 'sra', 'lic', 'ing', 'etc', 'vs',
        'prof', 'cap', 'gral', 'no', 'tel', 'cel'
    }
    
    @classmethod
    def tokenizar(cls, texto: str) -> List[str]:
        """Convierte texto en lista de tokens (palabras + puntuación)."""
        return cls.PATRON_TOKEN.findall(texto.lower())
    
    @classmethod
    def tokenizar_palabras(cls, texto: str) -> List[str]:
        """Convierte texto en lista de solo palabras (sin puntuación ni emoticones)."""
        tokens = cls.PATRON_PALABRA.findall(texto.lower())
        # Filtrar emoticones y tokens cortos sin sentido
        return [t for t in tokens if t not in cls.TOKENS_IGNORAR and len(t) > 1]
    
    @classmethod
    def es_palabra_valida(cls, token: str) -> bool:
        """Verifica si un token es una palabra válida para estadísticas."""
        token_lower = token.lower()
        if token_lower in cls.TOKENS_IGNORAR:
            return False
        if len(token) < 2:
            return False
        # Verificar que tenga al menos una letra
        return bool(cls.PATRON_PALABRA.match(token))
    
    @classmethod
    def dividir_oraciones(cls, texto: str) -> List[str]:
        """
        Divide texto en oraciones de forma inteligente.
        """
        # Proteger abreviaturas
        for abrev in cls.ABREVIATURAS:
            texto = re.sub(rf'\b{abrev}\.', f'{abrev}<PUNTO>', texto, flags=re.IGNORECASE)
        
        # Dividir por puntuación de fin de oración
        texto = re.sub(r'([.!?¿¡])\s+', r'\1<SPLIT>', texto)
        
        # Restaurar abreviaturas
        texto = texto.replace('<PUNTO>', '.')
        
        oraciones = texto.split('<SPLIT>')
        return [o.strip() for o in oraciones if o.strip() and len(o.strip()) > 2]
    
    @classmethod
    def preparar_oracion(cls, tokens: List[str], n: int = 2) -> List[str]:
        """Agrega tokens de inicio y fin según el orden del n-grama."""
        inicios = [cls.INICIO] * (n - 1)
        return inicios + tokens + [cls.FIN]


# ============================================================
# MODELO DE MARKOV AVANZADO
# ============================================================

class ModeloMarkovAvanzado:
    """
    Modelo de Markov con:
    - Múltiples órdenes (uni, bi, tri-gramas)
    - Backoff inteligente
    - Suavizado Kneser-Ney simplificado
    - Generación con temperatura
    """
    
    def __init__(self, orden_max: int = 3, suavizado: float = 0.75):
        self.orden_max = orden_max
        self.suavizado = suavizado
        
        # Contadores para cada orden
        self.ngram_counts: Dict[int, Counter] = {i: Counter() for i in range(1, orden_max + 1)}
        self.context_counts: Dict[int, Counter] = {i: Counter() for i in range(1, orden_max + 1)}
        
        # Vocabulario
        self.vocab: Set[str] = set()
        
        # Estadísticas
        self.total_tokens = 0
        self.total_oraciones = 0
    
    def entrenar(self, corpus: List[str], verbose: bool = True):
        """
        Entrena el modelo con un corpus.
        """
        if verbose:
            print(f"\n{'='*50}")
            print("Entrenando Modelo de Markov Avanzado")
            print(f"{'='*50}")
            print(f"Corpus: {len(corpus)} mensajes")
            print(f"Orden máximo: {self.orden_max}-gramas")
        
        for mensaje in corpus:
            # Dividir en oraciones
            oraciones = Tokenizador.dividir_oraciones(mensaje)
            
            for oracion in oraciones:
                tokens = Tokenizador.tokenizar(oracion)
                if not tokens:
                    continue
                
                self.vocab.update(tokens)
                self.total_tokens += len(tokens)
                self.total_oraciones += 1
                
                # Preparar tokens con inicio/fin
                tokens_prep = Tokenizador.preparar_oracion(tokens, self.orden_max)
                
                # Contar n-gramas de todos los órdenes
                for n in range(1, self.orden_max + 1):
                    for i in range(len(tokens_prep) - n + 1):
                        if n == 1:
                            # Unigrama
                            self.ngram_counts[1][tokens_prep[i]] += 1
                        else:
                            # N-grama (n >= 2)
                            contexto = tuple(tokens_prep[i:i + n - 1])
                            palabra = tokens_prep[i + n - 1]
                            self.ngram_counts[n][(contexto, palabra)] += 1
                            self.context_counts[n][contexto] += 1
        
        # Agregar tokens especiales
        self.vocab.add(Tokenizador.FIN)
        
        if verbose:
            print(f"\nResultados del entrenamiento:")
            print(f"  • Vocabulario: {len(self.vocab)} palabras únicas")
            print(f"  • Oraciones: {self.total_oraciones}")
            for n in range(1, self.orden_max + 1):
                print(f"  • {n}-gramas únicos: {len(self.ngram_counts[n])}")
    
    def probabilidad(self, palabra: str, contexto: Tuple[str, ...], orden: int) -> float:
        """
        Calcula P(palabra | contexto) con suavizado.
        """
        if orden == 1:
            # Unigrama
            count = self.ngram_counts[1].get(palabra, 0)
            return (count + self.suavizado) / (self.total_tokens + self.suavizado * len(self.vocab))
        else:
            # N-grama
            ngram_count = self.ngram_counts[orden].get((contexto, palabra), 0)
            context_count = self.context_counts[orden].get(contexto, 0)
            
            if context_count == 0:
                return 0.0
            
            return (ngram_count + self.suavizado) / (context_count + self.suavizado * len(self.vocab))
    
    def probabilidad_backoff(self, palabra: str, contexto: List[str]) -> float:
        """
        Calcula probabilidad con backoff entre órdenes.
        """
        # Intentar desde el orden más alto
        for n in range(min(len(contexto) + 1, self.orden_max), 0, -1):
            if n == 1:
                return self.probabilidad(palabra, (), 1)
            else:
                ctx = tuple(contexto[-(n-1):])
                prob = self.probabilidad(palabra, ctx, n)
                if prob > 0:
                    return prob
        
        # Fallback a distribución uniforme
        return 1.0 / len(self.vocab) if self.vocab else 0.0
    
    def siguiente_palabra(self, contexto: List[str], temperatura: float = 1.0,
                          top_k: Optional[int] = None, modo: str = 'muestreo') -> str:
        """
        Predice la siguiente palabra.
        
        Args:
            contexto: Lista de palabras anteriores
            temperatura: Control de aleatoriedad (>1 más aleatorio)
            top_k: Si se especifica, solo considera las top_k palabras
            modo: 'muestreo' o 'greedy'
        """
        # Determinar orden a usar
        orden = min(len(contexto) + 1, self.orden_max)
        
        # Obtener candidatos
        if orden == 1:
            candidatos = dict(self.ngram_counts[1])
        else:
            ctx = tuple(contexto[-(orden-1):])
            candidatos = {}
            for (c, palabra), count in self.ngram_counts[orden].items():
                if c == ctx:
                    candidatos[palabra] = count
            
            # Si no hay candidatos, hacer backoff
            if not candidatos and orden > 1:
                return self.siguiente_palabra(contexto[:-1] if contexto else [], 
                                               temperatura, top_k, modo)
        
        if not candidatos:
            return Tokenizador.FIN
        
        # Convertir a probabilidades
        palabras = list(candidatos.keys())
        counts = list(candidatos.values())
        total = sum(counts)
        probs = [c / total for c in counts]
        
        # Aplicar top_k
        if top_k and len(palabras) > top_k:
            indices = sorted(range(len(probs)), key=lambda i: probs[i], reverse=True)[:top_k]
            palabras = [palabras[i] for i in indices]
            probs = [probs[i] for i in indices]
            total = sum(probs)
            probs = [p / total for p in probs]
        
        # Modo greedy
        if modo == 'greedy':
            return palabras[probs.index(max(probs))]
        
        # Aplicar temperatura
        if temperatura != 1.0:
            probs = [p ** (1.0 / temperatura) for p in probs]
            total = sum(probs)
            probs = [p / total for p in probs]
        
        # Muestreo
        return random.choices(palabras, weights=probs, k=1)[0]
    
    def generar(self, inicio: Optional[str] = None, max_palabras: int = 30,
                temperatura: float = 0.8, top_k: Optional[int] = 50,
                modo: str = 'muestreo', evitar_repeticion: bool = True) -> str:
        """
        Genera texto nuevo utilizando el modelo de Markov entrenado.
        
        El método construye secuencias de palabras condicionadas por el contexto
        previo, aplicando técnicas de control de aleatoriedad y prevención de
        bucles repetitivos.
        
        Args:
            inicio: Texto inicial para condicionar la generación. Si se proporciona,
                   el modelo continuará a partir de estas palabras.
            max_palabras: Límite superior de palabras a generar (excluyendo tokens
                         especiales de inicio/fin).
            temperatura: Factor de escala para la distribución de probabilidad.
                        Valores < 1.0 producen texto más conservador y predecible.
                        Valores > 1.0 aumentan la variabilidad y creatividad.
            top_k: Restringe la selección a las k palabras más probables.
                  None desactiva esta restricción.
            modo: Estrategia de selección de palabras:
                 - 'muestreo': Selección probabilística ponderada por temperatura.
                 - 'greedy': Selecciona siempre la palabra más probable.
            evitar_repeticion: Activa el mecanismo de ventana deslizante para
                              prevenir ciclos de palabras repetidas.
        
        Returns:
            Cadena de texto generada con las palabras separadas por espacios.
        """
        # Inicialización del contexto y buffer de palabras
        if inicio:
            tokens_inicio = Tokenizador.tokenizar(inicio)
            palabras: List[str] = list(tokens_inicio)
            contexto: List[str] = [Tokenizador.INICIO] * (self.orden_max - 1) + tokens_inicio
        else:
            palabras = []
            contexto = [Tokenizador.INICIO] * (self.orden_max - 1)
        
        # Ventana deslizante para control de repeticiones (FIFO con tamaño fijo)
        palabras_recientes: Optional[deque] = None
        if evitar_repeticion:
            palabras_recientes = deque(palabras[-5:], maxlen=5)
        
        intentos_max = 3
        
        for _ in range(max_palabras):
            siguiente = None
            temp_actual = temperatura
            
            # Intentos múltiples para evitar repeticiones o terminación prematura
            for intento in range(intentos_max):
                candidato = self.siguiente_palabra(
                    contexto[-(self.orden_max - 1):],
                    temperatura=temp_actual,
                    top_k=top_k,
                    modo=modo if intento == 0 else 'muestreo'
                )
                
                # Aceptar token de fin si ya hay contenido generado
                if candidato == Tokenizador.FIN:
                    if palabras:
                        siguiente = candidato
                    break
                
                # Verificar restricción de repetición
                if not evitar_repeticion or palabras_recientes is None or candidato not in palabras_recientes:
                    siguiente = candidato
                    break
                
                # Incrementar temperatura para aumentar diversidad en reintentos
                temp_actual *= 1.2
            
            # Condición de terminación
            if siguiente is None or siguiente == Tokenizador.FIN:
                break
            
            # Actualizar estado
            palabras.append(siguiente)
            contexto.append(siguiente)
            
            if evitar_repeticion and palabras_recientes is not None:
                palabras_recientes.append(siguiente)
        
        return ' '.join(palabras)
    
    def generar_multiples(self, n: int = 5, **kwargs) -> List[str]:
        """Genera múltiples textos."""
        return [self.generar(**kwargs) for _ in range(n)]
    
    def predecir(self, texto: str, top_k: int = 5) -> List[Tuple[str, float]]:
        """Predice las siguientes palabras más probables."""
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
    
    def probabilidad_oracion(self, texto: str) -> float:
        """Calcula log-probabilidad de una oración."""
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
    
    def perplejidad(self, texto: str) -> float:
        """Calcula perplejidad (menor = mejor)."""
        tokens = Tokenizador.tokenizar(texto)
        if not tokens:
            return float('inf')
        
        log_prob = self.probabilidad_oracion(texto)
        return math.exp(-log_prob / (len(tokens) + 1))


# ============================================================
# GENERADOR DE PERSONALIDAD (CLASE PRINCIPAL)
# ============================================================

class GeneradorPersonalidad:
    """
    Generador de texto que imita el estilo de una persona.
    Combina carga multiformato + limpieza + modelo Markov avanzado.
    """
    
    def __init__(self, nombre: str = "Usuario"):
        self.nombre = nombre
        self.modelo: Optional[ModeloMarkovAvanzado] = None
        self.corpus: List[str] = []
        self.estadisticas: Dict = {}
    
    def cargar_archivos(self, rutas: List[str], nombre_persona: Optional[str] = None):
        """
        Carga mensajes de múltiples archivos.
        Detecta automáticamente el formato (WhatsApp, Messenger, CSV).
        """
        self.corpus = CargadorMultiformato.cargar_multiples(rutas, nombre_persona)
        return self
    
    def cargar_whatsapp(self, ruta: str, nombre_persona: Optional[str] = None):
        """Carga un archivo de WhatsApp."""
        self.corpus = CargadorMultiformato.cargar_whatsapp(ruta, nombre_persona)
        return self
    
    def cargar_messenger(self, ruta: str, nombre_persona: Optional[str] = None):
        """Carga un archivo JSON de Messenger."""
        self.corpus = CargadorMultiformato.cargar_messenger(ruta, nombre_persona)
        return self
    
    def cargar_lista(self, mensajes: List[str]):
        """Carga una lista de mensajes directamente."""
        self.corpus = [LimpiadorTexto.limpiar(m) for m in mensajes if m.strip()]
        self.corpus = [m for m in self.corpus if m]  # Eliminar vacíos
        print(f"Cargados {len(self.corpus)} mensajes")
        return self
    
    def entrenar(self, orden_max: int = 3, verbose: bool = True):
        """Entrena el modelo."""
        if not self.corpus:
            raise ValueError("No hay corpus cargado. Use cargar_archivos() primero.")
        
        self.modelo = ModeloMarkovAvanzado(orden_max=orden_max)
        self.modelo.entrenar(self.corpus, verbose=verbose)
        self._calcular_estadisticas()
        
        return self
    
    def _calcular_estadisticas(self):
        """Calcula estadísticas del corpus (solo palabras, sin puntuación ni emoticones)."""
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
            'longitud_max': max(longitudes) if longitudes else 0,
            'longitud_min': min(longitudes) if longitudes else 0,
        }
    
    def mostrar_estadisticas(self):
        """Muestra estadísticas."""
        print(f"\n{'='*50}")
        print(f"📊 Estadísticas de '{self.nombre}'")
        print(f"{'='*50}")
        print(f"Total mensajes: {self.estadisticas['total_mensajes']}")
        print(f"Total palabras: {self.estadisticas['total_palabras']}")
        print(f"Vocabulario: {self.estadisticas['vocabulario_unico']} palabras únicas")
        print(f"Longitud promedio: {self.estadisticas['longitud_promedio']:.1f} palabras")
        print(f"\n🔤 Palabras más frecuentes:")
        for palabra, freq in self.estadisticas['palabras_frecuentes'][:10]:
            print(f"  '{palabra}': {freq}")
    
    def generar(self, inicio: Optional[str] = None, max_palabras: int = 30,
                temperatura: float = 0.8, **kwargs) -> str:
        """
        Genera texto imitando el estilo lingüístico del corpus entrenado.
        
        Args:
            inicio: Fragmento de texto para iniciar la generación.
            max_palabras: Cantidad máxima de palabras a producir.
            temperatura: Control de aleatoriedad (0.5-0.7 conservador, >1.0 creativo).
            **kwargs: Parámetros adicionales para el modelo (top_k, modo, evitar_repeticion).
        
        Returns:
            Texto generado como cadena de caracteres.
        
        Raises:
            ValueError: Si el modelo no ha sido entrenado previamente.
        """
        if not self.modelo:
            raise ValueError("Modelo no entrenado. Use entrenar() primero.")
        
        return self.modelo.generar(
            inicio=inicio,
            max_palabras=max_palabras,
            temperatura=temperatura,
            **kwargs
        )
    
    def generar_multiples(self, n: int = 5, **kwargs) -> List[str]:
        """
        Genera múltiples textos independientes.
        
        Args:
            n: Cantidad de textos a generar.
            **kwargs: Parámetros de generación (inicio, temperatura, etc.).
        
        Returns:
            Lista de textos generados.
        """
        return [self.generar(**kwargs) for _ in range(n)]
    
    def generar_best_of(self, n_candidatos: int = 10, 
                        devolver_detalles: bool = False, **kwargs) -> str | Dict:
        """
        Genera múltiples candidatos y selecciona el más coherente.
        
        Este método implementa una estrategia de re-ranking: genera N textos
        candidatos y utiliza la log-probabilidad del modelo para seleccionar
        el que mejor se ajusta a los patrones aprendidos del corpus.
        
        Esta técnica mejora significativamente la calidad de las generaciones
        sin requerir cambios en la arquitectura del modelo, aprovechando
        las métricas de evaluación ya implementadas.
        
        Args:
            n_candidatos: Número de textos candidatos a generar internamente.
                         Valores típicos: 5-15. Mayor N = mejor calidad pero
                         más tiempo de ejecución.
            devolver_detalles: Si es True, retorna un diccionario con métricas
                              de todos los candidatos evaluados.
            **kwargs: Parámetros de generación (inicio, max_palabras, temperatura).
        
        Returns:
            Si devolver_detalles es False: El texto con mayor log-probabilidad.
            Si devolver_detalles es True: Diccionario con estructura:
                - mejor_texto: El texto seleccionado.
                - mejor_log_probabilidad: Score del texto seleccionado.
                - mejor_perplejidad: Perplejidad del texto seleccionado.
                - candidatos: Lista de todos los candidatos con sus métricas.
        
        Raises:
            ValueError: Si el modelo no ha sido entrenado previamente.
        
        Example:
            >>> gen.generar_best_of(n_candidatos=10, temperatura=0.7, max_palabras=25)
            'ya ni modo pues así es la vida'
        """
        if not self.modelo:
            raise ValueError("Modelo no entrenado. Use entrenar() primero.")
        
        # Generar candidatos y calcular métricas de coherencia
        candidatos = []
        for _ in range(max(1, n_candidatos)):
            texto = self.generar(**kwargs)
            if texto:  # Ignorar generaciones vacías
                log_p = self.modelo.probabilidad_oracion(texto)
                perp = self.modelo.perplejidad(texto)
                candidatos.append({
                    "texto": texto,
                    "log_probabilidad": log_p,
                    "perplejidad": perp,
                })
        
        # Manejar caso sin candidatos válidos
        if not candidatos:
            if devolver_detalles:
                return {
                    "mejor_texto": "",
                    "mejor_log_probabilidad": float("-inf"),
                    "mejor_perplejidad": float("inf"),
                    "candidatos": [],
                }
            return ""
        
        # Seleccionar candidato con mayor log-probabilidad (más coherente)
        mejor = max(candidatos, key=lambda c: c["log_probabilidad"])
        
        if devolver_detalles:
            return {
                "mejor_texto": mejor["texto"],
                "mejor_log_probabilidad": mejor["log_probabilidad"],
                "mejor_perplejidad": mejor["perplejidad"],
                "candidatos": candidatos,
            }
        
        return mejor["texto"]
    
    def predecir(self, texto: str, top_k: int = 5) -> List[Tuple[str, float]]:
        """Predice siguientes palabras."""
        if not self.modelo:
            raise ValueError("Modelo no entrenado.")
        return self.modelo.predecir(texto, top_k)
    
    def evaluar(self, texto: str) -> Dict:
        """Evalúa probabilidad de un texto."""
        if not self.modelo:
            raise ValueError("Modelo no entrenado.")
        
        return {
            'log_probabilidad': self.modelo.probabilidad_oracion(texto),
            'perplejidad': self.modelo.perplejidad(texto)
        }


# ============================================================
# COMPARADOR DE PERSONALIDADES
# ============================================================

class ComparadorPersonalidades:
    """Compara textos entre múltiples personalidades."""
    
    def __init__(self):
        self.generadores: Dict[str, GeneradorPersonalidad] = {}
    
    def agregar(self, generador: GeneradorPersonalidad):
        """Agrega un generador."""
        self.generadores[generador.nombre] = generador
    
    def clasificar(self, texto: str) -> List[Tuple[str, float]]:
        """Clasifica quién probablemente escribió el texto."""
        scores = []
        
        for nombre, gen in self.generadores.items():
            perp = gen.modelo.perplejidad(texto)
            score = 1.0 / (perp + 1e-10)
            scores.append((nombre, score))
        
        total = sum(s[1] for s in scores)
        scores = [(n, s/total) for n, s in scores]
        scores.sort(key=lambda x: x[1], reverse=True)
        
        return scores


# ============================================================
# DEMO
# ============================================================

def demo():
    """Demostración del generador."""
    
    # Corpus de ejemplo
    corpus_ejemplo = [
        "Hola qué onda cómo estás",
        "Ya llegué a mi casa",
        "Qué crees que pasó hoy",
        "No manches está muy difícil",
        "Ya sabes cómo es la cosa",
        "Te digo que no se puede hacer eso",
        "Está bien vamos a ver qué pasa",
        "No pues sí tienes razón",
        "Ya ves que siempre es lo mismo",
        "Bueno pues ni modo qué se va a hacer",
        "Oye y qué pasó con eso que me dijiste",
        "No sé la verdad está bien raro",
        "Ya me voy a dormir estoy muy cansado",
        "Mañana hablamos va cuídate",
        "Sale pues nos vemos luego",
        "Ya llegué está muy lejos la verdad",
        "Qué onda ya comiste algo",
        "No todavía no tengo mucha hambre",
        "Está bien entonces hablamos al rato",
        "Sí claro no hay ningún problema",
    ] * 3  # Repetir para tener más datos
    
    print("="*60)
    print("🤖 DEMO: Generador de Texto Avanzado v2.0")
    print("="*60)
    
    # Crear generador
    gen = GeneradorPersonalidad("Demo")
    gen.cargar_lista(corpus_ejemplo)
    gen.entrenar(orden_max=3)
    gen.mostrar_estadisticas()
    
    # Generar texto
    print(f"\n{'='*50}")
    print("✨ TEXTO GENERADO")
    print(f"{'='*50}")
    
    print("\n--- Sin inicio (aleatorio) ---")
    for i in range(5):
        texto = gen.generar(temperatura=0.8)
        print(f"  {i+1}. {texto}")
    
    print("\n--- Con inicio específico ---")
    inicios = ["no sé", "ya llegué", "qué onda", "está bien"]
    for inicio in inicios:
        texto = gen.generar(inicio=inicio, temperatura=0.7)
        print(f"  '{inicio}...' → {texto}")
    
    # Predicción
    print(f"\n{'='*50}")
    print("🔮 PREDICCIÓN")
    print(f"{'='*50}")
    
    for frase in ["no", "ya llegué", "está bien"]:
        preds = gen.predecir(frase, top_k=5)
        print(f"\n'{frase}' →")
        for palabra, prob in preds:
            print(f"    {palabra}: {prob:.3f}")
    
    return gen


if __name__ == "__main__":
    demo()
    
    print("\n" + "="*60)
    print("📖 USO DEL GENERADOR")
    print("="*60)
    print("""
# Cargar múltiples archivos (WhatsApp + Messenger)
gen = GeneradorPersonalidad("MiNombre")
gen.cargar_archivos([
    "chat_whatsapp.txt",
    "messenger_1.json",
    "messenger_2.json"
], nombre_persona="MiNombre")  # Opcional: filtrar por persona

gen.entrenar(orden_max=3)

# Generar texto
texto = gen.generar(temperatura=0.8)
print(texto)

# Con inicio específico
texto = gen.generar(inicio="hola qué onda", temperatura=0.7)

# Predecir siguiente palabra
predicciones = gen.predecir("no sé", top_k=5)
""")
