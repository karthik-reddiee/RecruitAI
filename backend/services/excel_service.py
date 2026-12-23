
from io import BytesIO
from openpyxl import load_workbook
from database.db import get_connection


EXPECTED_HEADERS = [
    "Candidate Name",
    "Phone Number",
    "Email",
    "Position",
    "Experience",
    "Preferred Language",
    "Contact Consent",
]

SUPPORTED_LANGUAGES = {"english", "telugu", "hindi"}


def normalize_phone(value):
    if value is None:
        return ""

    if isinstance(value, float) and value.is_integer():
        value = int(value)

    return str(value).strip()


def parse_consent(value):
    if isinstance(value, bool):
        return value

    if value is None:
        return None

    normalized = str(value).strip().lower()

    if normalized in {"yes", "true", "1"}:
        return True

    if normalized in {"no", "false", "0"}:
        return False

    return None


def preview_candidates(file_bytes: bytes):
    """
    Read an Excel workbook, validate its candidate rows,
    and identify duplicates without inserting anything.
    """

    try:
        workbook = load_workbook(
            filename=BytesIO(file_bytes),
            read_only=True,
            data_only=True,
        )
    except Exception:
        return {
            "success": False,
            "message": "Unable to read the Excel file. Please upload a valid .xlsx workbook.",
            "total_rows": 0,
            "valid_count": 0,
            "invalid_count": 0,
            "valid_candidates": [],
            "errors": [],
        }

    if "Candidates" not in workbook.sheetnames:
        workbook.close()
        return {
            "success": False,
            "message": "The workbook must contain a worksheet named 'Candidates'.",
            "total_rows": 0,
            "valid_count": 0,
            "invalid_count": 0,
            "valid_candidates": [],
            "errors": [],
        }

    worksheet = workbook["Candidates"]

    headers = [
        str(cell).strip() if cell is not None else ""
        for cell in next(
            worksheet.iter_rows(min_row=1, max_row=1, values_only=True),
            (),
        )
    ]

    if headers != EXPECTED_HEADERS:
        workbook.close()
        return {
            "success": False,
            "message": "Excel headers do not match the required format.",
            "expected_headers": EXPECTED_HEADERS,
            "received_headers": headers,
            "total_rows": 0,
            "valid_count": 0,
            "invalid_count": 0,
            "valid_candidates": [],
            "errors": [],
        }

    valid_candidates = []
    errors = []
    seen_phones = set()

    with get_connection() as connection:
        existing_phones = {
            row["phone_number"]
            for row in connection.execute(
                "SELECT phone_number FROM candidates"
            ).fetchall()
        }

    total_rows = 0

    for row_number, row in enumerate(
        worksheet.iter_rows(min_row=2, values_only=True),
        start=2,
    ):
        if not any(value is not None and str(value).strip() for value in row):
            continue

        total_rows += 1

        candidate = dict(zip(EXPECTED_HEADERS, row))
        row_errors = []

        name = str(candidate["Candidate Name"] or "").strip()
        phone = normalize_phone(candidate["Phone Number"])
        email = candidate["Email"]
        position = str(candidate["Position"] or "").strip()
        experience_value = candidate["Experience"]
        language = str(candidate["Preferred Language"] or "").strip()
        consent = parse_consent(candidate["Contact Consent"])

        if len(name) < 2:
            row_errors.append("Candidate name must contain at least 2 characters.")

        if not phone.isdigit() or not 10 <= len(phone) <= 15:
            row_errors.append("Phone number must contain 10–15 digits.")

        if phone in seen_phones:
            row_errors.append("Duplicate phone number within the Excel file.")
        elif phone in existing_phones:
            row_errors.append("Candidate with this phone number already exists.")

        if not position:
            row_errors.append("Position is required.")

        try:
            experience = float(experience_value)

            if experience < 0:
                row_errors.append("Experience cannot be negative.")
        except (TypeError, ValueError):
            experience = None
            row_errors.append("Experience must be a valid non-negative number.")

        if language.lower() not in SUPPORTED_LANGUAGES:
            row_errors.append(
                "Preferred language must be English, Telugu, or Hindi."
            )

        if consent is None:
            row_errors.append("Contact Consent must be Yes or No.")

        if email is not None:
            email = str(email).strip() or None

            if email and ("@" not in email or "." not in email.split("@")[-1]):
                row_errors.append("Email address is invalid.")

        if phone:
            seen_phones.add(phone)

        if row_errors:
            errors.append({
                "row_number": row_number,
                "candidate_name": name,
                "errors": row_errors,
            })
            continue

        valid_candidates.append({
            "candidate_name": name,
            "phone_number": phone,
            "email": email,
            "position": position,
            "experience": experience,
            "preferred_language": language.title(),
            "contact_consent": consent,
        })

    workbook.close()

    return {
        "success": True,
        "message": "Excel file processed successfully.",
        "total_rows": total_rows,
        "valid_count": len(valid_candidates),
        "invalid_count": len(errors),
        "valid_candidates": valid_candidates,
        "errors": errors,
    }
