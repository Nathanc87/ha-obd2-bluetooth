"""Constants for the OBD-II Bluetooth (ELM327) integration."""

DOMAIN = "obd2_bluetooth"

CONF_IDENTITY = "identity"
CONF_ENGINE_RUNNING_ENTITY = "engine_running_entity"

DEFAULT_SCAN_INTERVAL = 5  # seconds between polls while connected
MIN_SCAN_INTERVAL = 2
MAX_SCAN_INTERVAL = 60

DISCOVERY_SECONDS = 12  # Bluetooth Classic inquiry time during setup

# Reconnect backoff while the adapter is asleep / out of range (seconds).
# Each failed page attempt ties up the radio for ~5 s, so don't hammer it.
BACKOFF_MIN = 15
BACKOFF_MAX = 300

# How often to retry PID support detection while the ECU isn't answering.
DETECT_RETRY = 30

# Suggested default cadence by sensor. Users can override every interval.
SENSOR_DEFAULT_INTERVALS = {
    "adapter_voltage_off": 30,
    "adapter_voltage_on": 10,
    "engine_rpm_off": 2,
    "engine_rpm_on": 1,
    "sync3_gps": 5,
    "adapter_voltage": 10,
    "ecu_voltage": 10,
    "rpm": 1,
    "speed": 2,
    "coolant_temp": 5,
    "oil_temp": 5,
    "intake_temp": 10,
    "ambient_temp": 30,
    "fuel_level": 30,
    "engine_load": 2,
    "throttle": 2,
    "intake_pressure": 5,
    "baro_pressure": 30,
    "maf": 2,
    "fuel_rate": 5,
    "run_time": 10,
    "dtc_count": 30,
    "check_engine": 30,
}

# Limit OBD requests per scheduler tick so large PID sets are spread over time.
MAX_REQUESTS_PER_UPDATE = 6
