"""Tri des tableaux par clic sur l'en-tête de colonne (FR-085).

Paramètre d'URL `?tri=<clé>` (ascendant) ou `?tri=-<clé>` (descendant). Un clic sur une
colonne la trie en ascendant, un second clic en descendant, et ainsi de suite. Les valeurs
vides restent en fin de liste dans les deux sens. Une clé inconnue est ignorée (tri par défaut).
"""

from dataclasses import dataclass
from functools import cache

from django.db import connection
from django.db.models import F
from django.db.models.functions import Collate, Lower

PARAM = "tri"
FRENCH = "fr-x-icu"  # collation ICU de PostgreSQL : « Écran » avec les E, casse ignorée


@cache
def _has_french_collation() -> bool:
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_collation WHERE collname = %s", [FRENCH])
        return cursor.fetchone() is not None


def text(expression):
    """Tri alphabétique à la française (accents, casse) ; à défaut, insensible à la casse."""
    if isinstance(expression, str):
        expression = F(expression)
    if _has_french_collation():
        return Collate(expression, FRENCH)
    return Lower(expression)


@dataclass(frozen=True)
class Column:
    key: str
    label: str
    ordering: tuple = ()  # expressions du tri ascendant ; vide = colonne non triable
    css: str = ""
    hint: str = ""  # précision pour les lecteurs d'écran, ajoutée au libellé

    @property
    def sortable(self) -> bool:
        return bool(self.ordering)


@dataclass(frozen=True)
class Sort:
    column: Column | None
    descending: bool = False

    @property
    def value(self) -> str:
        if self.column is None:
            return ""
        return ("-" if self.descending else "") + self.column.key


def parse(request, columns: list[Column]) -> Sort:
    raw = (request.GET.get(PARAM) or "").strip()
    descending = raw.startswith("-")
    key = raw.removeprefix("-")
    for column in columns:
        if column.sortable and column.key == key:
            return Sort(column, descending)
    return Sort(None)


def apply(queryset, sort: Sort, tiebreak=("-pk",)):
    """Trie le queryset selon la colonne choisie ; sans choix, le queryset est inchangé."""
    if sort.column is None:
        return queryset
    expressions = []
    for item in sort.column.ordering:
        expr = F(item) if isinstance(item, str) else item
        expressions.append(
            expr.desc(nulls_last=True) if sort.descending else expr.asc(nulls_last=True)
        )
    return queryset.order_by(*expressions, *tiebreak)


def headers(request, columns: list[Column], sort: Sort) -> list[dict]:
    """En-têtes à afficher : lien de tri (la page revient à 1) et état `aria-sort`."""
    result = []
    for column in columns:
        header = {"column": column, "url": "", "state": "", "next": ""}
        if column.sortable:
            active = sort.column is not None and sort.column.key == column.key
            descending_next = active and not sort.descending
            query = request.GET.copy()
            query.pop("page", None)
            query[PARAM] = ("-" if descending_next else "") + column.key
            header["url"] = "?" + query.urlencode()
            header["state"] = (
                ("descending" if sort.descending else "ascending") if active else "none"
            )
            header["next"] = "décroissant" if descending_next else "croissant"
        result.append(header)
    return result
