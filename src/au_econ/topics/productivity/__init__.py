"""Productivity: the fuller productivity assessment, built on the National Accounts.

Labour and multifactor productivity with the corporations' net capital stock (5204.0 annual,
interpolated quarterly with 5206.0 investment, depreciation derived year by year), growth
accounting, capital deepening, business investment, capex, credit and lending, and Okun's law.
The labour force and unemployed come from the Labour Force Survey, linked before 1978 to a
frozen copy of the discontinued Modellers' Database (1364.0.15.003).
"""

# --- dependencies
from readabs import metacol as mc

from au_econ.sources.abs import fetch_release
from au_econ.topics.productivity import capital, investment, okun, productivity
from au_econ.topics.productivity.common import ProductivityData, used_often

# --- module contract
RELEASE = ("productivity",)
TOPICS = ("economy",)
TITLE = "Productivity"

# --- constants
NATIONAL_ACCOUNTS = "5206.0"
MOCK_UP = "Mock-up"  # placeholder tables the ABS ships with the National Accounts


# --- data
def fetch() -> ProductivityData:
    """Fetch the National Accounts (without the mock-up tables) and the series several charts share."""
    release = fetch_release(NATIONAL_ACCOUNTS)
    meta = release.meta[~release.meta[mc.table].str.contains(MOCK_UP)]
    return ProductivityData(
        data=release.data, meta=meta, source=release.source, used=used_often(release.data, meta)
    )


# --- table of contents, in run order
CHARTS = (*productivity.CHARTS, *capital.CHARTS, *investment.CHARTS, *okun.CHARTS)
