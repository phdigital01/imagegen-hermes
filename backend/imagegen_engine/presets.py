"""Prompt presets: genres, styles and their prompt fragments."""
from __future__ import annotations

from typing import Any, Dict, List

# ---------------------------------------------------------------------------
# Production genres (C4) + negatives per genre (C5)
# ---------------------------------------------------------------------------

GENRES: List[Dict[str, Any]] = [
    {
        "id": "ad_product",
        "label": "Publicidade de produto",
        "structure": (
            "hero product photography — subject as the star, controlled environment, "
            "studio or lifestyle set, precise lighting on materials, brand-quality finish"
        ),
        "negative": (
            "deformed product, warped logo, extra parts, wrong proportions, "
            "missing details, blurry label, reflections of camera, plastic look"
        ),
    },
    {
        "id": "editorial_fashion",
        "label": "Editorial de moda",
        "structure": (
            "fashion editorial — model, styling, expressive pose, magazine cover feel, "
            "cinematic color grade, negative space for text"
        ),
        "negative": (
            "extra fingers, deformed hands, unnatural pose, cheap look, "
            "oversaturated, warped garment, bad anatomy"
        ),
    },
    {
        "id": "architecture",
        "label": "Arquitetura",
        "structure": (
            "architectural photography — strong geometry, clean lines, scale reference, "
            "natural or golden light, landscape orientation, realistic materials"
        ),
        "negative": (
            "crooked lines, warped perspective, unrealistic scale, distorted windows, "
            "cluttered scene, oversharpened, floating elements"
        ),
    },
    {
        "id": "gastronomy",
        "label": "Gastronomia",
        "structure": (
            "food photography — appetizing texture, steam, garnish detail, "
            "warm directional light, shallow depth of field, styling composition"
        ),
        "negative": (
            "soggy look, plastic food, burnt edges, unappetizing, wrong color of ingredients, "
            "overcooked, flat lighting"
        ),
    },
    {
        "id": "portrait",
        "label": "Retrato editorial",
        "structure": (
            "editorial portrait — natural skin texture, expressive eyes, "
            "controlled light (window/softbox), shallow DOF, genuine expression"
        ),
        "negative": (
            "waxy skin, extra fingers, deformed hands, bad anatomy, double chin, "
            "oversmoothed, uncanny expression, deformed ears"
        ),
    },
    {
        "id": "brand_scene",
        "label": "Cena de marca",
        "structure": (
            "brand lifestyle scene — product integrated in a real environment, "
            "aspirational mood, consistent palette, storytelling composition"
        ),
        "negative": (
            "inconsistent branding, wrong logo, cluttered, cheap stock feel, "
            "distracting background, off-brand colors"
        ),
    },
]

GENRE_BY_SUBJECT: Dict[str, str] = {
    "pessoa": "portrait",
    "moda": "editorial_fashion",
    "objeto_produto": "ad_product",
    "food": "gastronomy",
    "ambiente_arquitetura": "architecture",
    "veiculo": "ad_product",
    "paisagem": "architecture",
    "animal": "portrait",
}

SUBJECT_TYPES: List[Dict[str, str]] = [
    {"value": "livre", "label": "Livre"},
    {"value": "pessoa", "label": "Pessoa"},
    {"value": "objeto_produto", "label": "Objeto / Produto"},
    {"value": "food", "label": "Comida"},
    {"value": "animal", "label": "Animal"},
    {"value": "ambiente_arquitetura", "label": "Ambiente / Arquitetura"},
    {"value": "veiculo", "label": "Veículo"},
    {"value": "abstrato", "label": "Abstrato"},
    {"value": "paisagem", "label": "Paisagem"},
    {"value": "moda", "label": "Moda"},
]

REFERENCE_PURPOSES: List[str] = [
    "Estilo", "Cores", "Iluminação", "Fundo", "Roupa", "Produto",
    "Textura", "Composição", "Pose",
]

SEMANTIC_ROLES: List[Dict[str, Any]] = [
    {
        "value": "object_primary", "label": "O Produto / Objeto",
        "description": "O elemento central da imagem — forma e detalhes preservados",
        "default_authority": "authoritative", "fidelity": 95,
        "keep": ["Composição", "Textura", "Estilo"], "vary": [],
        "weights": {"colors": 90, "lighting": 60, "composition": 50, "textures": 95},
    },
    {
        "value": "context_application", "label": "O Ambiente / Cenário",
        "description": "O cenário onde o objeto será integrado",
        "default_authority": "contextual", "fidelity": 60,
        "keep": ["Composição", "Iluminação"], "vary": ["Fundo", "Estilo"],
        "weights": {"colors": 60, "lighting": 80, "composition": 90, "textures": 50},
    },
    {
        "value": "style_reference", "label": "O Estilo Visual",
        "description": "A linguagem visual, paleta e estética a seguir",
        "default_authority": "contextual", "fidelity": 70,
        "keep": ["Paleta de cores", "Estilo"], "vary": ["Composição", "Fundo"],
        "weights": {"colors": 95, "lighting": 70, "composition": 40, "textures": 80},
    },
    {
        "value": "lighting_reference", "label": "A Iluminação / Clima",
        "description": "O tipo de luz, atmosfera e mood",
        "default_authority": "contextual", "fidelity": 65,
        "keep": ["Iluminação", "Atmosfera"], "vary": ["Composição", "Fundo", "Estilo"],
        "weights": {"colors": 50, "lighting": 95, "composition": 30, "textures": 40},
    },
]

KEEP_VARY_OPTIONS: List[str] = [
    "Composição", "Paleta de cores", "Iluminação", "Estilo", "Textura",
    "Pose", "Atmosfera", "Fundo",
]

VISUAL_STYLES: List[str] = [
    "Fotorrealista", "Cinematográfico", "Ilustração Digital", "3D Render",
    "Minimalista", "Luxo", "Anime", "Aquarela", "Flat/Vetor", "Pixel Art",
    "Pintura a Óleo", "Cyberpunk", "Arte Fantasia", "Retrô/Vintage",
    "Pop Art", "Surreal", "Editorial", "Concept Art",
]

STYLE_DESCRIPTIONS: Dict[str, str] = {
    "Fotorrealista": "Produtos, pessoas e cenas com materiais e luz naturais.",
    "Cinematográfico": "Narrativa visual, contraste e cor de filme.",
    "Ilustração Digital": "Ilustração limpa com controle de formas e cores.",
    "3D Render": "Objetos e ambientes com acabamento de render 3D.",
    "Minimalista": "Poucos elementos, espaço negativo e composição limpa.",
    "Luxo": "Acabamento premium, materiais ricos e iluminação controlada.",
    "Anime": "Personagens e cenas inspirados em animação japonesa.",
    "Aquarela": "Pinceladas translúcidas, papel e bordas orgânicas.",
    "Flat/Vetor": "Formas planas, contornos claros e aparência vetorial.",
    "Pixel Art": "Blocos de pixels visíveis e paleta limitada.",
    "Pintura a Óleo": "Textura de tinta, pinceladas e profundidade pictórica.",
    "Cyberpunk": "Tecnologia, neon, chuva e atmosfera urbana futurista.",
    "Arte Fantasia": "Mundos imaginários, detalhes épicos e atmosfera fantástica.",
    "Retrô/Vintage": "Cores, textura e acabamento inspirados em décadas passadas.",
    "Pop Art": "Cores fortes, contraste alto e linguagem gráfica expressiva.",
    "Surreal": "Combinações impossíveis e lógica visual de sonho.",
    "Editorial": "Direção de arte de revista, moda e publicidade.",
    "Concept Art": "Exploração de personagens, ambientes e ideias visuais.",
}

MOOD_OPTIONS: List[str] = [
    "Alegre", "Dramático", "Sombrio", "Calmo", "Futurista", "Nostálgico",
]

LENSES: List[str] = [
    "14mm", "24mm", "35mm", "50mm", "85mm", "105mm macro", "135mm", "200mm+",
]

APERTURES: List[str] = ["f/1.4", "f/2.8", "f/5.6", "f/11"]

LIGHTING_OPTIONS: List[str] = [
    "Golden Hour", "Neon", "Studio Softbox", "Natural", "Dramatic",
    "Backlit", "Rim Light", "Volumetric", "Low Key", "High Key",
]

ANGLE_OPTIONS: List[str] = [
    "Top-down", "Frontal", "3/4", "Low Angle", "Eye Level", "Overhead",
    "Worm's Eye",
]

SUBJECT_DISTANCES: List[Dict[str, str]] = [
    {"value": "closeup", "label": "Close-up (detalhes)", "prompt_phrase": "close-up shot"},
    {"value": "portrait", "label": "Retrato / Meio corpo", "prompt_phrase": "medium shot"},
    {"value": "american", "label": "Plano americano", "prompt_phrase": "medium-wide shot"},
    {"value": "full", "label": "Corpo inteiro", "prompt_phrase": "full-body shot"},
    {"value": "wide", "label": "Plano geral (ambiente)", "prompt_phrase": "wide shot, the surroundings dominate the frame"},
]

V4_ASPECT_RATIOS: List[Dict[str, str]] = [
    {"value": "auto", "hint": "Automático"},
    {"value": "1:1", "hint": "Quadrado"},
    {"value": "21:9", "hint": "Ultrapanorâmica"},
    {"value": "16:9", "hint": "Tela panorâmica"},
    {"value": "9:16", "hint": "Story para mídias sociais"},
    {"value": "3:4", "hint": "Tradicional"},
    {"value": "4:5", "hint": "Postagem para mídias sociais"},
    {"value": "5:4", "hint": "Flexível"},
    {"value": "4:3", "hint": "Clássico"},
    {"value": "3:2", "hint": "Padrão"},
    {"value": "2:3", "hint": "Retrato"},
]

PLATFORM_PRESETS: Dict[str, Dict[str, str]] = {
    "feed": {"label": "Feed (Instagram)", "aspect_ratio": "1:1"},
    "story": {"label": "Story (9:16)", "aspect_ratio": "9:16"},
    "post": {"label": "Post vertical (4:5)", "aspect_ratio": "4:5"},
    "youtube": {"label": "YouTube (16:9)", "aspect_ratio": "16:9"},
    "banner": {"label": "Banner (21:9)", "aspect_ratio": "21:9"},
    "twitter": {"label": "X / Twitter (16:9)", "aspect_ratio": "16:9"},
    "blog": {"label": "Blog (3:2)", "aspect_ratio": "3:2"},
    "livestream": {"label": "Live (16:9)", "aspect_ratio": "16:9"},
}

STRUCTURED_FIELDS: Dict[str, List[Dict[str, Any]]] = {
    "livre": [],
    "objeto_produto": [
        {"key": "material", "label": "Material", "type": "chips", "options": ["Metal", "Madeira", "Vidro", "Plástico", "Couro", "Cerâmica", "Tecido", "Papel"]},
        {"key": "dominantColor", "label": "Cor dominante", "type": "text"},
        {"key": "state", "label": "Estado", "type": "chips", "options": ["Novo", "Vintage", "Usado", "Em movimento", "Estático"]},
        {"key": "context", "label": "Contexto", "type": "chips", "options": ["Studio", "Mesa", "Natureza", "Urbano", "Mão segurando", "Em uso"]},
    ],
    "food": [
        {"key": "foodType", "label": "Tipo de comida", "type": "chips", "options": ["Prato pronto", "Ingrediente", "Sobremesa", "Bebida", "Snack", "Saudável"]},
        {"key": "visualTemp", "label": "Temperatura visual", "type": "chips", "options": ["Quente (vapor)", "Frio (condensação)", "Ambiente", "Congelado"]},
        {"key": "presentation", "label": "Apresentação", "type": "chips", "options": ["Emplatado", "Rústico", "Minimalista", "Abundante", "Desconstruído"]},
    ],
    "ambiente_arquitetura": [
        {"key": "space", "label": "Espaço", "type": "chips", "options": ["Interno", "Externo"]},
        {"key": "timeOfDay", "label": "Horário", "type": "chips", "options": ["Manhã", "Meio-dia", "Tarde", "Golden Hour", "Noite", "Blue Hour"]},
        {"key": "weather", "label": "Clima", "type": "chips", "options": ["Céu limpo", "Nublado", "Chuva", "Névoa", "Neve"]},
        {"key": "season", "label": "Estação", "type": "chips", "options": ["Primavera", "Verão", "Outono", "Inverno"]},
    ],
    "animal": [
        {"key": "species", "label": "Espécie", "type": "text"},
        {"key": "phase", "label": "Fase", "type": "chips", "options": ["Filhote", "Adulto", "Idoso"]},
        {"key": "action", "label": "Ação", "type": "chips", "options": ["Parado", "Correndo", "Dormindo", "Comendo", "Brincando", "Voando", "Nadando"]},
    ],
    "pessoa": [
        {"key": "ageGender", "label": "Idade / Gênero", "type": "text"},
        {"key": "expression", "label": "Expressão", "type": "chips", "options": ["Sorrindo", "Sério", "Pensativo", "Confiante", "Relaxado", "Determinado"]},
        {"key": "clothing", "label": "Estilo de roupa", "type": "chips", "options": ["Casual", "Formal", "Esportivo", "Elegante", "Streetwear", "Minimalista"]},
        {"key": "pose", "label": "Pose", "type": "chips", "options": ["De pé", "Sentado", "Andando", "Close-up", "Meio corpo", "Corpo inteiro"]},
    ],
    "moda": [
        {"key": "garment", "label": "Peça", "type": "text"},
        {"key": "fabric", "label": "Tecido", "type": "chips", "options": ["Algodão", "Seda", "Linho", "Couro", "Denim", "Tricô", "Sintético"]},
        {"key": "fashionSeason", "label": "Estação", "type": "chips", "options": ["Primavera/Verão", "Outono/Inverno", "Resort", "Atemporal"]},
        {"key": "fashionStyle", "label": "Abordagem", "type": "chips", "options": ["Editorial", "Comercial", "Streetstyle", "Haute Couture"]},
    ],
    "veiculo": [
        {"key": "vehicleType", "label": "Tipo", "type": "chips", "options": ["Carro", "Moto", "Bicicleta", "Caminhão", "Barco", "Avião"]},
        {"key": "vehicleState", "label": "Estado", "type": "chips", "options": ["Parado", "Em movimento", "Estacionado", "Em curva"]},
        {"key": "vehicleColor", "label": "Cor", "type": "text"},
    ],
    "abstrato": [
        {"key": "abstractStyle", "label": "Estilo abstrato", "type": "chips", "options": ["Fluido", "Geométrico", "Orgânico", "Fractal", "Glitch", "Gradiente"]},
        {"key": "abstractMood", "label": "Mood", "type": "chips", "options": ["Energético", "Calmo", "Misterioso", "Alegre", "Dramático"]},
    ],
    "paisagem": [
        {"key": "landscapeType", "label": "Tipo", "type": "chips", "options": ["Montanha", "Praia", "Floresta", "Deserto", "Cidade", "Campo", "Lago", "Rio"]},
        {"key": "landscapeTime", "label": "Horário", "type": "chips", "options": ["Nascer do sol", "Meio-dia", "Pôr do sol", "Noite", "Blue Hour"]},
        {"key": "landscapeWeather", "label": "Clima", "type": "chips", "options": ["Céu limpo", "Nuvens dramáticas", "Névoa", "Tempestade", "Arco-íris"]},
    ],
}

DEFAULT_NEGATIVES: Dict[str, str] = {
    "livre": "blurry, low quality, watermark, text, deformed, distorted, ugly, bad anatomy",
    "pessoa": "deformed hands, extra fingers, blurry face, watermark, text, low quality, distorted features, unnatural skin",
    "objeto_produto": "text, watermark, blurry, low quality, wrong proportions, distorted shape, bad lighting",
    "food": "unappetizing, blurry, low quality, watermark, text, artificial looking, bad plating",
    "animal": "deformed, extra limbs, blurry, watermark, text, low quality, unnatural anatomy",
    "ambiente_arquitetura": "distorted lines, blurry, watermark, text, low quality, impossible geometry",
    "veiculo": "distorted body, wrong proportions, blurry, watermark, text, low quality",
    "abstrato": "blurry, low quality, watermark, text, muddy colors",
    "paisagem": "blurry, low quality, watermark, text, oversaturated, artificial looking",
    "moda": "deformed hands, extra fingers, distorted fabric, blurry, watermark, text, low quality",
}

GENERIC_NEGATIVE = "blurry, low quality, watermark, text, deformed, distorted, ugly, bad anatomy"

# ---------------------------------------------------------------------------
# Prompt phrases. Option values above are stable ids shown through the UI's
# translations; only these English phrases ever reach a prompt. An option that
# is missing here adds nothing to the prompt.
# ---------------------------------------------------------------------------

STYLE_PHRASES: Dict[str, str] = {
    "Fotorrealista": "photorealistic photograph",
    "Cinematográfico": "cinematic film still",
    "Ilustração Digital": "digital illustration",
    "3D Render": "3D render",
    "Minimalista": "minimalist composition",
    "Luxo": "luxury aesthetic with premium materials",
    "Anime": "anime style",
    "Aquarela": "watercolor painting",
    "Flat/Vetor": "flat vector illustration",
    "Pixel Art": "pixel art",
    "Pintura a Óleo": "oil painting",
    "Cyberpunk": "cyberpunk style",
    "Arte Fantasia": "fantasy art",
    "Retrô/Vintage": "retro vintage style",
    "Pop Art": "pop art",
    "Surreal": "surreal art",
    "Editorial": "editorial art direction",
    "Concept Art": "concept art",
}

MOOD_PHRASES: Dict[str, str] = {
    "Alegre": "cheerful mood",
    "Dramático": "dramatic mood",
    "Sombrio": "gloomy mood",
    "Calmo": "calm mood",
    "Futurista": "futuristic mood",
    "Nostálgico": "nostalgic mood",
}

ANGLE_PHRASES: Dict[str, str] = {
    "Top-down": "top-down view",
    "Frontal": "frontal view",
    "3/4": "three-quarter view",
    "Low Angle": "low angle view",
    "Eye Level": "eye level view",
    "Overhead": "overhead view",
    "Worm's Eye": "worm's-eye view",
}

# {} is the chosen option's phrase (or the typed text). Fields hold lists of options or free text.
FIELD_PHRASES: Dict[str, str] = {
    "material": "made of {}", "dominantColor": "dominant color {}", "state": "{}", "context": "{}",
    "foodType": "{}", "visualTemp": "{}", "presentation": "{} presentation",
    "space": "{}", "timeOfDay": "at {}", "weather": "{}", "season": "in {}",
    "species": "{}", "phase": "{}", "action": "{}",
    "ageGender": "{}", "expression": "{} expression", "clothing": "{} clothing", "pose": "{}",
    "garment": "{}", "fabric": "{} fabric", "fashionSeason": "{} collection", "fashionStyle": "{} fashion",
    "vehicleType": "{}", "vehicleState": "{}", "vehicleColor": "{} color",
    "abstractStyle": "{} abstract forms", "abstractMood": "{} feel",
    "landscapeType": "{}", "landscapeTime": "at {}", "landscapeWeather": "{}",
}

OPTION_PHRASES: Dict[str, str] = {
    # Product
    "Metal": "metal", "Madeira": "wood", "Vidro": "glass", "Plástico": "plastic", "Couro": "leather",
    "Cerâmica": "ceramic", "Tecido": "fabric", "Papel": "paper",
    "Novo": "brand new", "Vintage": "vintage", "Usado": "worn and used", "Em movimento": "in motion",
    "Estático": "still", "Studio": "in a studio", "Mesa": "on a table", "Natureza": "in nature",
    "Urbano": "in an urban setting", "Mão segurando": "held in a hand", "Em uso": "in use",
    # Food
    "Prato pronto": "plated dish", "Ingrediente": "ingredient", "Sobremesa": "dessert", "Bebida": "drink",
    "Snack": "snack", "Saudável": "healthy food", "Quente (vapor)": "hot and steaming",
    "Frio (condensação)": "cold with condensation", "Ambiente": "room temperature", "Congelado": "frozen",
    "Emplatado": "plated", "Rústico": "rustic", "Minimalista": "minimalist", "Abundante": "abundant",
    "Desconstruído": "deconstructed",
    # Place and time
    "Interno": "interior", "Externo": "exterior", "Manhã": "morning", "Meio-dia": "midday",
    "Tarde": "afternoon", "Golden Hour": "golden hour", "Noite": "night", "Blue Hour": "blue hour",
    "Céu limpo": "clear sky", "Nublado": "overcast sky", "Chuva": "rain", "Névoa": "fog", "Neve": "snow",
    "Primavera": "spring", "Verão": "summer", "Outono": "autumn", "Inverno": "winter",
    # Animal
    "Filhote": "young", "Adulto": "adult", "Idoso": "old", "Parado": "standing still", "Correndo": "running",
    "Dormindo": "sleeping", "Comendo": "eating", "Brincando": "playing", "Voando": "flying",
    "Nadando": "swimming",
    # Person
    "Sorrindo": "smiling", "Sério": "serious", "Pensativo": "thoughtful", "Confiante": "confident",
    "Relaxado": "relaxed", "Determinado": "determined", "Casual": "casual", "Formal": "formal",
    "Esportivo": "sporty", "Elegante": "elegant", "Streetwear": "streetwear", "De pé": "standing",
    "Sentado": "sitting", "Andando": "walking", "Close-up": "close-up", "Meio corpo": "waist-up",
    "Corpo inteiro": "full body",
    # Fashion
    "Algodão": "cotton", "Seda": "silk", "Linho": "linen", "Denim": "denim", "Tricô": "knit",
    "Sintético": "synthetic", "Primavera/Verão": "spring/summer", "Outono/Inverno": "fall/winter",
    "Resort": "resort", "Atemporal": "timeless", "Editorial": "editorial", "Comercial": "commercial",
    "Streetstyle": "street style", "Haute Couture": "haute couture",
    # Vehicle
    "Carro": "car", "Moto": "motorcycle", "Bicicleta": "bicycle", "Caminhão": "truck", "Barco": "boat",
    "Avião": "airplane", "Estacionado": "parked", "Em curva": "cornering",
    # Abstract
    "Fluido": "fluid", "Geométrico": "geometric", "Orgânico": "organic", "Fractal": "fractal",
    "Glitch": "glitch", "Gradiente": "gradient", "Energético": "energetic", "Calmo": "calm",
    "Misterioso": "mysterious", "Alegre": "cheerful", "Dramático": "dramatic",
    # Landscape
    "Montanha": "mountains", "Praia": "beach", "Floresta": "forest", "Deserto": "desert", "Cidade": "city",
    "Campo": "countryside", "Lago": "lake", "Rio": "river", "Nascer do sol": "sunrise", "Pôr do sol": "sunset",
    "Nuvens dramáticas": "dramatic clouds", "Tempestade": "storm", "Arco-íris": "rainbow",
}

ZONE_LABELS: Dict[str, str] = {
    "top": "top", "bottom": "bottom", "left": "left", "right": "right",
    "center": "center",
}

# Clean-zone values come from the UI in English; older drafts saved them in Portuguese.
INTENSITY_MAP: Dict[str, str] = {
    "Fully clean": "completely clean and empty",
    "Moderately clean": "mostly clean, with minimal detail",
    "Lightly clean": "slightly clear, with few subtle details",
    "Totalmente limpa": "completely clean and empty",
    "Moderadamente limpa": "mostly clean, with minimal detail",
    "Levemente limpa": "slightly clear, with few subtle details",
}

TONE_MAP: Dict[str, str] = {
    "Automatic": "", "Neutral": "neutral", "Warm": "warm", "Cold": "cool",
    "Automática": "", "Neutra": "neutral", "Quente": "warm", "Fria": "cool",
}
