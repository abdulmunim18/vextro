"""Response contract for a smart-inventory recommendation.

The five names in the module brief stay on every response. The other fields
are the stock, lead time, and model details needed to read that recommendation.
Illustrative numbers such as 100 units, a reorder point of 65, and a
confidence of 0.85 are not defaults and are not filled in here.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ForecastPeriod = Literal["next_7_days", "next_14_days", "next_30_days"]
ForecastMethod = Literal["auto", "historical_mean", "saved_sarima"]
StockStatus = Literal["below_reorder_point", "at_reorder_point", "above_reorder_point"]
GapPolicy = Literal["zero_inside_own_window", "observed_days_only", "prepared_panel"]
DemandSeriesLabel = Literal[
    "request_sales",
    "request_daily_demand",
    "prepared_synthetic_panel",
    "sales_records",
]
StockSource = Literal["request", "business_products.stock_level"]


class SaleInput(BaseModel):
    """One accepted sale. Quantity is the units sold on that date."""

    model_config = ConfigDict(extra="forbid")

    sale_date: date
    quantity: int = Field(gt=0)


class DailyDemandInput(BaseModel):
    """One prepared day. Zero is an observed or filled demand, not a missing sale."""

    model_config = ConfigDict(extra="forbid")

    sale_date: date
    daily_demand: int = Field(ge=0)


class InventoryInferRequest(BaseModel):
    """Sales, a daily series, or one saved synthetic product. Not more than one."""

    model_config = ConfigDict(extra="forbid")

    business_product_id: int = Field(ge=1)
    sales: list[SaleInput] = Field(default_factory=list)
    daily_demand: list[DailyDemandInput] = Field(default_factory=list)
    trained_product_id: str | None = None
    current_stock: float = Field(ge=0)
    lead_time_days: float = Field(ge=0, le=365)
    service_level: float = Field(default=0.95, gt=0, lt=1)
    planning_days: int = Field(default=7, ge=0, le=90)
    on_order: float = Field(default=0, ge=0)
    horizon_days: Literal[7, 14, 30] = 30
    forecast_method: ForecastMethod = "historical_mean"
    gap_policy: Literal["zero_inside_own_window", "observed_days_only"] = "zero_inside_own_window"

    @model_validator(mode="after")
    def one_demand_source(self) -> "InventoryInferRequest":
        trained = self.trained_product_id.strip() if self.trained_product_id else ""
        sources = sum(
            (
                bool(self.sales),
                bool(self.daily_demand),
                bool(trained),
            )
        )
        if sources != 1:
            raise ValueError(
                "Provide sales, a daily demand series, or a trained_product_id."
            )
        if self.forecast_method == "saved_sarima" and not trained:
            raise ValueError(
                "The saved SARIMA forecast is available for a trained_product_id only."
            )
        object.__setattr__(self, "trained_product_id", trained or None)
        return self


class ConfidenceInputs(BaseModel):
    """The two test errors used to calculate confidence. Both come from evaluation.json."""

    model_config = ConfigDict(extra="forbid")

    horizon_days: Literal[7, 14, 30]
    method_name: str
    method_mae: float = Field(ge=0)
    naive_mae: float = Field(ge=0)


class PreprocessingReport(BaseModel):
    """What the daily series contains after aggregation."""

    model_config = ConfigDict(extra="forbid")

    input_rows: int = Field(ge=0)
    history_start: date
    history_end: date
    history_days: int = Field(ge=2)
    observed_days: int = Field(ge=0)
    zero_days: int = Field(ge=0)
    quantity_sum: int = Field(ge=0)
    gap_policy: GapPolicy
    demand_source_counts: dict[str, int]
    longest_run_without_sales: int = Field(default=0, ge=0)
    warnings: list[str] = Field(default_factory=list)


class BacktestReport(BaseModel):
    """How the chosen method did on this product's own past windows."""

    model_config = ConfigDict(extra="forbid")

    method: str
    horizon_days: int = Field(ge=1)
    validation_windows: int = Field(ge=0)
    test_windows: int = Field(ge=0)
    metrics: dict[str, dict[str, float | None]]


class WeekdayMean(BaseModel):
    """Mean demand on one weekday of the preprocessed series."""

    model_config = ConfigDict(extra="forbid")

    weekday: str
    mean_demand: float = Field(ge=0)


class SeasonalityReport(BaseModel):
    """Weekday means, and whether the forecast used calendar events."""

    model_config = ConfigDict(extra="forbid")

    available: bool
    weekday_means: list[WeekdayMean]
    weekday_range: float | None = Field(default=None, ge=0)
    holiday_calendar_joined: bool
    note: str


class SmartInventoryResponse(BaseModel):
    """Inventory recommendation for one business product."""

    model_config = ConfigDict(extra="forbid")

    business_product_id: int = Field(ge=1)
    forecast_period: ForecastPeriod
    expected_units: float = Field(ge=0)
    reorder_point: float = Field(ge=0)
    confidence: float = Field(ge=0, le=1)
    current_stock: float = Field(ge=0)
    lead_time_days: float = Field(ge=0)
    safety_stock: float = Field(ge=0)
    recommended_stock: float = Field(ge=0)
    recommended_order_quantity: float = Field(ge=0)
    stock_status: StockStatus
    low_stock: bool
    model_version: Literal["demand-sarima-v1", "demand-engine-v2"]
    forecast_method: ForecastMethod
    confidence_calculation: str = Field(min_length=20)
    confidence_scope: Literal["method_proof_test_window", "product_backtest", "not_evaluated"]
    confidence_inputs: ConfidenceInputs | None
    demand_series_id: str | None
    demand_series_label: DemandSeriesLabel
    stock_source: StockSource
    lead_time_source: Literal["request"]
    service_level: float = Field(gt=0, lt=1)
    z_score: float
    planning_days: int = Field(ge=0)
    on_order: float = Field(ge=0)
    inventory_position: float = Field(ge=0)
    average_daily_demand: float = Field(ge=0)
    std_daily_demand: float = Field(ge=0)
    expected_demand_during_lead_time: float = Field(ge=0)
    reorder_point_average: float = Field(ge=0)
    reorder_point_forecast: float | None = Field(default=None, ge=0)
    saved_model_expected_units: float | None = Field(default=None, ge=0)
    selected_model_name: str
    product_model_loaded: bool
    stored_reorder_level: int | None = Field(default=None, ge=0)
    is_active: bool | None
    preprocessing: PreprocessingReport
    seasonality: SeasonalityReport
    forecast_days_filled_by_average: float = Field(ge=0)
    daily_forecast: list[float] = Field(default_factory=list)
    forecast_start: date | None = None
    backtest: BacktestReport | None = None
    assumptions: list[str] = Field(min_length=1)
    limitations: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def fields_agree(self) -> "SmartInventoryResponse":
        if self.low_stock is not (self.stock_status == "below_reorder_point"):
            raise ValueError("low_stock must be true only when stock is below the reorder point.")
        horizon = int(self.forecast_period.removeprefix("next_").removesuffix("_days"))
        if self.confidence_inputs is not None and self.confidence_inputs.horizon_days != horizon:
            raise ValueError("The confidence horizon must be the forecast period.")
        if (self.confidence_inputs is None) is not (self.confidence_scope == "not_evaluated"):
            raise ValueError("Only an unevaluated forecast may omit the confidence inputs.")
        if self.product_model_loaded and self.saved_model_expected_units is None:
            raise ValueError("A loaded product model must include its expected units.")
        if self.saved_model_expected_units is not None and not self.product_model_loaded:
            raise ValueError("Saved-model units require the product model to be loaded.")
        if self.forecast_method == "saved_sarima" and not self.product_model_loaded:
            raise ValueError("The saved SARIMA method requires a loaded product model.")
        if self.seasonality.holiday_calendar_joined and (
            self.backtest is None or self.backtest.method != "calendar"
        ):
            raise ValueError("A calendar is used only when the calendar method was chosen.")
        return self
