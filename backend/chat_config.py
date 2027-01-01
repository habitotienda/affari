"""Todo lo editable del chatbot: límites diarios, acceso a modelos y tamaños."""
PLANS = {  # msgs/tokens por día con las claves de KEYS; tiers permitidos; intentos de fallback
    "free":    {"label": "Gratis",     "msgs": 0,  "tokens": 0,     "tiers": [],                               "tries": 0},
    "trial":   {"label": "Prueba Pro", "msgs": 5,  "tokens": 2500,  "tiers": ["light"],                        "tries": 2},
    "pro":     {"label": "Pro",        "msgs": 20, "tokens": 12000, "tiers": ["light", "standard"],            "tries": 4},
    "negocio": {"label": "Negocio",    "msgs": 60, "tokens": 40000, "tiers": ["light", "standard", "premium"], "tries": 8},
}
MAX_INPUT, HISTORY, MAX_OUT, MAX_OUT_PRODUCT = 500, 4, 300, 1500
SYSTEM = "Sos el asistente de Affari para comercios. Respondé en español, en 2 a 4 frases o una lista breve, salvo que pidan más detalle. No inventes datos."
