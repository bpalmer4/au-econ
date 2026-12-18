"""Shared pieces of the Labour Force module: tables, descriptions, windows and series lookup."""

# --- dependencies
from typing import TYPE_CHECKING

import readabs as ra
from readabs import metacol as mc

from au_econ.series.population import smoothed_monthly_pop_growth

if TYPE_CHECKING:
    import pandas as pd

    from au_econ.sources.abs import AbsRelease

# --- tables: the whole release is huge and slow to load, so only these are read
MAIN = "62020001"  # labour force status by sex, Australia
HOURS = "62020017"  # hours worked by state and sex
UNDERUTILISED = "62020X28"  # underutilised persons by state and sex; also the state employment series
AGE = "62020011"  # labour force status by age and sex, Original (was 6291.0.55.001 table 1)
INDUSTRY = "62020021_MTH"  # employed persons by state and industry division, Original, monthly
OCCUPATION = "62020023_MTH"  # employed persons by occupation major group (OSCA) and sex, Original, monthly
TABLES = (MAIN, HOURS, UNDERUTILISED, AGE, INDUSTRY, OCCUPATION)

# --- series types and units
TREND, SEASONALLY_ADJUSTED, ORIGINAL = "Trend", "Seasonally Adjusted", "Original"
THOUSANDS, PERCENT = "000", "Percent"
THOUSANDS_PER_MONTH = "Thousands per month"  # y-axis label for monthly changes in counts
STYPE_SHORT = {SEASONALLY_ADJUSTED: "Seas Adj", TREND: "Trend", ORIGINAL: "Orig"}  # for titles

# --- data item descriptions
EMPLOYED = "Employed total ;  Persons ;"
FT_PT_DIDS = {  # chart label: description
    "Full-time": "> Employed full-time ;  Persons ;",
    "Part-time": "> Employed part-time ;  Persons ;",
}
UNEMPLOYED = "Unemployed total ;  Persons ;"
LABOUR_FORCE = "Labour force total ;  Persons ;"
CIVILIAN_POPULATION = "Civilian population aged 15 years and over ;  Persons ;"
UNEMPLOYMENT_RATE = "Unemployment rate ;  Persons ;"
PARTICIPATION_RATE = "Participation rate ;  Persons ;"
HOURS_WORKED = "Monthly hours worked in all jobs ;  Persons ;"
EMPLOYMENT_RATIO = "Employment to population ratio ;  Persons ;"
UNDEREMPLOYED = "Underemployed total ;  Persons ;"
UNDEREMPLOYMENT_RATIO = "Underemployment ratio (proportion of employed) ;  Persons ;"
UNDERUTILISATION_RATE = "Underutilisation rate ;  Persons ;"

STATES = (
    "New South Wales",
    "Victoria",
    "Queensland",
    "South Australia",
    "Western Australia",
    "Tasmania",
    "Northern Territory",
    "Australian Capital Territory",
)

# --- chart windows
line_starts = 0, -40  # four years and a bit
THREE_YEARS = 37  # months shown by the short charts: three years plus the month growth starts from


def get_series(
    release: AbsRelease,
    table: str,
    did: str,
    stype: str,
    *,
    exact_match: bool = False,
) -> tuple[pd.Series, str]:
    """Return one series from the release, selected by table, description and series type, with its units."""
    _table, series_id, units = ra.find_abs_id(
        release.meta,
        {table: mc.table, did: mc.did, stype: mc.stype},
        exact_match=exact_match,
        verbose=False,
    )
    return release.data[table][series_id], units


def breakeven_jobs_growth(release: AbsRelease) -> tuple[pd.Series, pd.Series]:
    """Return the monthly employment growth that holds the unemployment and participation rates, ('000).

    Breakeven(t) = PR(t) x (1 - UR(t)) x smoothed monthly civilian population growth (see
    series.population.smoothed_monthly_pop_growth). Returns (breakeven, smoothed population growth).
    """
    population, _ = get_series(release, MAIN, CIVILIAN_POPULATION, ORIGINAL)
    rate = get_series(release, MAIN, UNEMPLOYMENT_RATE, SEASONALLY_ADJUSTED)[0] / 100
    participation = get_series(release, MAIN, PARTICIPATION_RATE, SEASONALLY_ADJUSTED)[0] / 100
    pop_growth = smoothed_monthly_pop_growth(population)
    return (participation * (1 - rate) * pop_growth).dropna(), pop_growth


MINOR_WORDS = frozenset(  # left lower case in titles, except as the first word
    {"a", "an", "and", "as", "at", "by", "for", "in", "of", "on", "or", "over", "the", "to", "vs"}
)


def title_case(text: str) -> str:
    """Capitalise each word except minor ones (after the first), leaving the rest of each word as is."""
    words = text.split(" ")
    return " ".join(
        word if (i and word.lower() in MINOR_WORDS) or not word else word[0].upper() + word[1:]
        for i, word in enumerate(words)
    )


def did_words(did: str) -> str:
    """Turn an ABS data item description into plain title words ("Employed Total Persons")."""
    return title_case(did.replace(" ;", "").replace("  ", " ").strip())
