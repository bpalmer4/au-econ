from typing import Any

import pandas as pd

class PredictionResults:
    def summary_frame(self, alpha: float = ...) -> pd.DataFrame: ...

class RegressionResults:
    params: pd.Series
    bse: pd.Series
    tvalues: pd.Series
    rsquared: float
    rsquared_adj: float
    resid: pd.Series
    def predict(self, exog: pd.DataFrame) -> pd.Series: ...
    def get_prediction(self, exog: pd.DataFrame) -> PredictionResults: ...
    def summary(self) -> Any: ...

class OLS:
    def __init__(self, endog: pd.Series, exog: pd.DataFrame) -> None: ...
    def fit(self, *, cov_type: str = ..., cov_kwds: dict[str, Any] | None = ...) -> RegressionResults: ...
