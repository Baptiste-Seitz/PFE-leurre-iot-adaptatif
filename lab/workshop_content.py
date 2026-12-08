"""Public records for a single, consistent hot-water circulation loop."""

from lab.contract import SHEETS

EQUIPMENT = {
    "B-01": ("Chaudière", "Production d'eau chaude",
             "En marche, le régulateur maintient l'eau près de 72,5 °C. "
             "À l'arrêt, la température et la pression diminuent progressivement."),
    "P-01": ("Pompe de circulation", "Boucle de retour",
             "La pompe tourne lorsque la chaudière est en marche. Vanne fermée, "
             "il n'y a plus de débit dans la branche, même si le moteur tourne."),
    "V-01": ("Vanne de ligne", "Distribution",
             "Une vanne ouverte permet la circulation. La fermeture coupe le débit, "
             "mais l'eau chaude ne refroidit pas instantanément."),
}


def inventory():
    return [{"tag": tag, "name": item[0], "area": item[1]} for tag, item in EQUIPMENT.items()]


def datasheet(tag):
    name, area, note = EQUIPMENT[tag]
    return {"tag": tag, "name": name, "area": area, "note": note, "loop": "Boucle B"}


SHEET_BY_TOPIC = {topic: tag for tag, topic in SHEETS.items()}
