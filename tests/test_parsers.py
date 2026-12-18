
from app.parsers import (
    parse_pan,
    parse_aadhaar,
    verhoeff_valid,
    merge_aadhaar,
)


def test_verhoeff_valid():
    assert verhoeff_valid("234567890124")


def test_verhoeff_invalid():
    assert not verhoeff_valid("234567890123")


def test_parse_pan():
    lines = [
        "INCOME TAX DEPARTMENT",
        "NAME",
        "AKHILESH KUMAR",
        "FATHER",
        "RAMESH KUMAR",
        "DATE OF BIRTH 01/02/1995",
        "ABCPP1234C",
    ]

    result = parse_pan(lines)

    assert result["pan_number"] == "ABCPP1234C"
    assert result["pan_valid_format"] is True
    assert result["entity_type"] == "Individual"
    assert result["name"] == "AKHILESH KUMAR"
    assert result["dob"] == "1995-02-01"


def test_parse_aadhaar():
    lines = [
        "Government of India",
        "Akhilesh Kumar",
        "DOB: 01/02/1995",
        "2345 6789 0124",
        "Male",
        "Address: 12 Main Road, Gonda, Uttar Pradesh 271001",
    ]

    result = parse_aadhaar(lines)

    assert result["aadhaar_number"] == "234567890124"
    assert result["aadhaar_checksum_valid"] is True
    assert result["name"] == "Akhilesh Kumar"
    assert result["side"] == "both"


def test_merge_aadhaar():
    front = {
        "side": "front",
        "aadhaar_number": "234567890124",
        "aadhaar_masked": "XXXX XXXX 0124",
        "aadhaar_checksum_valid": True,
        "name": "Akhilesh Kumar",
        "dob": "1995-02-01",
        "gender": "Male",
        "address": None,
    }

    back = {
        "side": "back",
        "aadhaar_number": None,
        "aadhaar_masked": None,
        "aadhaar_checksum_valid": False,
        "name": None,
        "dob": None,
        "gender": None,
        "address": {
            "state": "Uttar Pradesh",
            "pincode": "271001",
        },
    }

    result = merge_aadhaar([front, back])

    assert result["side"] == "both"
    assert result["name"] == "Akhilesh Kumar"
    assert result["address"]["state"] == "Uttar Pradesh"
