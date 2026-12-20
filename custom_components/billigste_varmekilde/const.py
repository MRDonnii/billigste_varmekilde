"""Constants for the Billigste Varmekilde integration."""

from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "billigste_varmekilde"
NAME = "Billigste Varmekilde"
SIGNAL_UPDATE = f"{DOMAIN}_update"

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.SWITCH,
    Platform.NUMBER,
]

# Primary heat source types
SOURCE_DISTRICT_HEATING = "fjernvarme"
SOURCE_GAS = "gas"
SOURCE_OIL = "olie"
SOURCE_OTHER = "andet"
SOURCE_HEAT_PUMP = "varmepumpe"
SOURCE_UNKNOWN = "ukendt"

PRIMARY_SOURCE_TYPES: tuple[str, ...] = (
    SOURCE_DISTRICT_HEATING,
    SOURCE_GAS,
    SOURCE_OIL,
    SOURCE_OTHER,
)

# Operating modes
MODE_RECOMMENDATION = "anbefaling"
MODE_AUTOMATIC = "automatisk"
CONTROL_MODES: tuple[str, ...] = (MODE_RECOMMENDATION, MODE_AUTOMATIC)

# Price resolution
RESOLUTION_AUTO = "auto"
RESOLUTION_QUARTER = "quarter"
RESOLUTION_HOUR = "hour"
PRICE_RESOLUTIONS: tuple[str, ...] = (RESOLUTION_AUTO, RESOLUTION_QUARTER, RESOLUTION_HOUR)

# Config keys — Step 1: Sources & sensors
CONF_PRIMARY_SOURCE_TYPE = "primary_source_type"
CONF_PRIMARY_PRICE_ENTITY = "primary_price_entity"
CONF_PRIMARY_FIXED_PRICE = "primary_fixed_price"
CONF_ELECTRICITY_PRICE_ENTITY = "electricity_price_entity"
CONF_TOMORROW_PRICE_ENTITY = "tomorrow_price_entity"
CONF_PRICE_RESOLUTION = "price_resolution"
CONF_OUTDOOR_TEMP_ENTITY = "outdoor_temp_entity"
CONF_OUTDOOR_TEMP_BACKUP_ENTITY = "outdoor_temp_backup_entity"

# Config keys — Step 2: COP curve & hysteresis
CONF_COP_MINUS7 = "cop_minus7"
CONF_COP_PLUS2 = "cop_plus2"
CONF_COP_PLUS7 = "cop_plus7"
CONF_COP_PLUS12 = "cop_plus12"
CONF_PRICE_MARGIN = "price_margin"
CONF_MIN_ON_DELAY_MINUTES = "min_on_delay_minutes"
CONF_MIN_OFF_DELAY_MINUTES = "min_off_delay_minutes"
CONF_HEAT_LOSS_W_PER_K = "heat_loss_w_per_k"
CONF_HEAT_PUMP_CAPACITY_KW = "heat_pump_capacity_kw"
CONF_PREHEAT_HOURS = "preheat_hours"
CONF_PREHEAT_HORIZON_HOURS = "preheat_horizon_hours"
CONF_PREHEAT_MAX_OUTDOOR_TEMP = "preheat_max_outdoor_temp"

# Config keys — Step 3: Automatic control & safety
CONF_CONTROL_MODE = "control_mode"
CONF_HEAT_PUMP_ENTITIES = "heat_pump_entities"
CONF_ROOM_THERMOSTAT_ENTITIES = "room_thermostat_entities"
CONF_DOOR_WINDOW_ENTITIES = "door_window_entities"
CONF_VACATION_ENTITY = "vacation_entity"
CONF_VACATION_STATE = "vacation_state"
CONF_LEAD_KELVIN = "lead_kelvin"
CONF_PREHEAT_KELVIN = "preheat_kelvin"
CONF_DEFAULT_TARGET_TEMP = "default_target_temp"
CONF_MAX_TARGET_TEMP = "max_target_temp"
CONF_MANUAL_PAUSE_MINUTES = "manual_pause_minutes"

# Config keys — Step 4: District heating efficiency & reporting
CONF_DH_SUPPLY_TEMP_ENTITY = "dh_supply_temp_entity"
CONF_DH_RETURN_TEMP_ENTITY = "dh_return_temp_entity"
CONF_DH_ENERGY_ENTITY = "dh_energy_entity"
CONF_DH_VOLUME_ENTITY = "dh_volume_entity"
CONF_DH_HOT_WATER_ENERGY_ENTITY = "dh_hot_water_energy_entity"
CONF_DH_MIN_COOLING_K = "dh_min_cooling_k"

# Defaults
DEFAULT_PRIMARY_SOURCE_TYPE = SOURCE_DISTRICT_HEATING
DEFAULT_PRIMARY_FIXED_PRICE = 0.60
DEFAULT_PRICE_RESOLUTION = RESOLUTION_AUTO
DEFAULT_COP_MINUS7 = 2.6
DEFAULT_COP_PLUS2 = 3.0
DEFAULT_COP_PLUS7 = 3.7
DEFAULT_COP_PLUS12 = 4.4
DEFAULT_MIN_COP = 1.5
DEFAULT_PRICE_MARGIN = 10.0
DEFAULT_MIN_ON_DELAY_MINUTES = 10
DEFAULT_MIN_OFF_DELAY_MINUTES = 15
DEFAULT_HEAT_LOSS_W_PER_K = 250.0
DEFAULT_HEAT_PUMP_CAPACITY_KW = 3.2
DEFAULT_PREHEAT_HOURS = 2.0
DEFAULT_PREHEAT_HORIZON_HOURS = 12
DEFAULT_PREHEAT_MAX_OUTDOOR_TEMP = 14.0

DEFAULT_CONTROL_MODE = MODE_RECOMMENDATION
DEFAULT_VACATION_STATE = "Ferie"
DEFAULT_LEAD_KELVIN = 0.5
DEFAULT_PREHEAT_KELVIN = 0.5
DEFAULT_DEFAULT_TARGET_TEMP = 21.0
DEFAULT_MAX_TARGET_TEMP = 26.0
DEFAULT_MANUAL_PAUSE_MINUTES = 180

DEFAULT_DH_MIN_COOLING_K = 25.0
DH_ACCEPTABLE_COOLING_OFFSET_K = 5.0
DH_WATER_HEAT_CAPACITY_KWH_PER_M3_K = 1.163
DEGREE_DAY_BASE_TEMP_C = 17.0

# Services
SERVICE_GENERATE_REPORT = "generate_report"
SERVICE_CLEAR_PAUSE = "clear_pause"
SERVICE_EVALUATE_NOW = "evaluate_now"

# Evaluation interval
EVAL_INTERVAL_SECONDS = 60
REPORT_REFRESH_INTERVAL_SECONDS = 900
