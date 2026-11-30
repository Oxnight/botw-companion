"""French "près de" before a place name: article and contraction, lower-cased common noun."""
from __future__ import annotations

# First word of a place name -> contracted form of "de" + article. Names that start
# with another word (towns, people, Divine Beasts) take a bare "de" or "d'".
_ARTICLES = {
    **dict.fromkeys(("balcon", "banc", "bazar", "cabinet", "couloir", "cratère", "deuxième", "domaine",
                     "grand", "guichet", "hameau", "laboratoire", "lac", "passage", "piédestal",
                     "plateau", "pont", "premier", "refuge", "relais", "repaire", "sanctuaire",
                     "temple", "viaduc", "village"), "du "),
    **dict.fromkeys(("bibliothèque", "chambre", "cité", "course", "fontaine", "forêt", "galerie", "salle",
                     "huitième", "mine", "muraille", "place", "source", "tour", "voie", "zone"), "de la "),
    **dict.fromkeys(("annexe", "embarcadère", "entrée", "étude", "île", "observatoire"), "de l'"),
    **dict.fromkeys(("colonnades", "escaliers", "falaises", "geôles", "quais", "quartiers", "ruines", "appartements", "seconds", "troisièmes",
                     "sources", "sœurs", "tumuli"), "des "),
}
# These take their article from the next word ("ancien château", "ancienne caserne").
_ADJECTIVES = {"ancien": "de l'", "ancienne": "de l'"}
# Part of a proper name: the capital letter stays.
_KEEP_CAPITAL = {"sœurs"}
# Labels capitalised in the data that the game writes in lower case inside a sentence.
_IN_SENTENCE = {"l'Orée de la Plaine": "l'orée de la plaine", "des Alpages": "des alpages"}


def near(name: str) -> str:
    """Return the phrase that follows "près", for example "du relais du lac"."""
    head = name.split(" ", 1)[0].lower()
    article = _ARTICLES.get(head) or _ADJECTIVES.get(head)
    if article:
        noun = name if head in _KEEP_CAPITAL else name[0].lower() + name[1:]
        for capitalised, in_sentence in _IN_SENTENCE.items():
            noun = noun.replace(capitalised, in_sentence)
        return article + noun
    if name[:1] in "AEÉÈIÎOUaeéèiîou":
        return f"d'{name}"
    return f"de {name}"
