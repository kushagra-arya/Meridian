"""Active terminal and scheduled refresh scope. Historical audits retain their original cohort."""

from typing import Literal, get_args

Country = Literal["USA", "IND"]
COUNTRIES: tuple[str, ...] = get_args(Country)
