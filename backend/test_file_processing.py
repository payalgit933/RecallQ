
from pathlib import Path
from services.file_processor import (
    extract_txt,
    extract_pdf,
    extract_docx,
    extract_text,
    validate_file
)

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = BASE_DIR / "uploads"

# TXT TEST
print("\n--- TXT FILE TEST ---")

try:
    result = extract_txt(str(UPLOAD_DIR / "sample.txt"))
    print("TXT extraction successful!")
    print(result)

except Exception as error:
    print("TXT ERROR:", error)


# PDF TEST
print("\n--- PDF FILE TEST ---")

try:
    result = extract_pdf(str(UPLOAD_DIR / "sample.pdf"))
    print("PDF extraction successful!")
    print(result)

except Exception as error:
    print("PDF ERROR:", error)
# DOCX TEST
print("\n--- DOCX FILE TEST ---")

try:
    result = extract_docx(str(UPLOAD_DIR / "sample.docx"))

    print("DOCX extraction successful!")
    print(result)

except Exception as error:
    print("DOCX ERROR:", error)
    # UNIFIED FILE PROCESSING TEST
print("\n--- UNIFIED FILE PROCESSING TEST ---")

try:
    result = extract_text(str(UPLOAD_DIR / "sample.docx"))
    print("Unified extraction successful!")
    print(result)

except Exception as error:
    print("ERROR:", error)
    # UNSUPPORTED FILE TEST
print("\n--- UNSUPPORTED FILE TEST ---")

try:
    extract_text(str(UPLOAD_DIR / "sample.jpg"))

except ValueError as error:
    print("Validation working:", error)
    # EMPTY FILE TEST
print("\n--- EMPTY FILE TEST ---")

try:
    extract_text(str(UPLOAD_DIR / "empty.txt"))

except ValueError as error:
    print("Empty file validation working:", error)


# MISSING FILE TEST
print("\n--- MISSING FILE TEST ---")

try:
    extract_text(str(UPLOAD_DIR / "missing.txt"))

except FileNotFoundError as error:
    print("Missing file validation working:", error)
    # REUSABLE FILE VALIDATION TEST
print("\n--- REUSABLE FILE VALIDATION TEST ---")

# Valid file
try:
    result = validate_file(str(UPLOAD_DIR / "sample.txt"))
    print("Valid file:", result)

except Exception as error:
    print("ERROR:", error)


# Empty file
try:
    validate_file(str(UPLOAD_DIR / "empty.txt"))

except ValueError as error:
    print("Empty file:", error)


# Missing file
try:
    validate_file(str(UPLOAD_DIR / "missing.txt"))

except FileNotFoundError as error:
    print("Missing file:", error)


# Unsupported file
try:
    validate_file(str(UPLOAD_DIR / "sample.jpg"))

except ValueError as error:
    print("Unsupported file:", error)