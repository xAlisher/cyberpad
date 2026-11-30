"""Known Bluetooth SIG UUIDs relevant to fitness machines (names only, no behaviour)."""

BASE_SUFFIX = "-0000-1000-8000-00805f9b34fb"


def short(uuid: str) -> str:
    """Return the 16-bit form ('2acd') for SIG-base UUIDs, else the full lowercase UUID."""
    u = uuid.lower()
    if u.endswith(BASE_SUFFIX) and u.startswith("0000"):
        return u[4:8]
    return u


def full(short16: str) -> str:
    return f"0000{short16.lower()}{BASE_SUFFIX}"


SERVICES = {
    "1800": "Generic Access",
    "1801": "Generic Attribute",
    "180a": "Device Information",
    "180d": "Heart Rate",
    "180f": "Battery",
    "1814": "Running Speed and Cadence",
    "1816": "Cycling Speed and Cadence",
    "1818": "Cycling Power",
    "1826": "Fitness Machine (FTMS)",
    "fe59": "Nordic DFU",
}

CHARACTERISTICS = {
    "2a00": "Device Name",
    "2a01": "Appearance",
    "2a04": "Peripheral Preferred Connection Parameters",
    "2a05": "Service Changed",
    "2aa6": "Central Address Resolution",
    "2a19": "Battery Level",
    "2a23": "System ID",
    "2a24": "Model Number",
    "2a25": "Serial Number",
    "2a26": "Firmware Revision",
    "2a27": "Hardware Revision",
    "2a28": "Software Revision",
    "2a29": "Manufacturer Name",
    "2a2a": "IEEE Regulatory Certification",
    "2a50": "PnP ID",
    "2a37": "Heart Rate Measurement",
    "2a53": "RSC Measurement",
    "2a54": "RSC Feature",
    "2acc": "Fitness Machine Feature",
    "2acd": "Treadmill Data",
    "2ace": "Cross Trainer Data",
    "2acf": "Step Climber Data",
    "2ad0": "Stair Climber Data",
    "2ad1": "Rower Data",
    "2ad2": "Indoor Bike Data",
    "2ad3": "Training Status",
    "2ad4": "Supported Speed Range",
    "2ad5": "Supported Inclination Range",
    "2ad6": "Supported Resistance Level Range",
    "2ad7": "Supported Heart Rate Range",
    "2ad8": "Supported Power Range",
    "2ad9": "Fitness Machine Control Point",
    "2ada": "Fitness Machine Status",
}

FTMS_SERVICE = full("1826")
TREADMILL_DATA = full("2acd")
CONTROL_POINT = full("2ad9")  # NEVER written by this app


def name_for(uuid: str, table: dict) -> str:
    return table.get(short(uuid), "")
