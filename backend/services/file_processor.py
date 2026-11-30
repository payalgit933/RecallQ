from docx import Document
def extract_txt(file_path):

    try:
        with open(file_path, "r", encoding="utf-8-sig") as file:
            text = file.read()

        if not text.strip():
            raise ValueError("The file is empty")

        return text.strip()

    except FileNotFoundError:
        raise FileNotFoundError("File not found")

    except UnicodeDecodeError:
        raise ValueError("Unable to read file encoding")

import pymupdf


def extract_pdf(file_path):

    document = pymupdf.open(file_path)

    try:
        extracted_text = ""

        for page in document:
            extracted_text += page.get_text() + "\n"

        if not extracted_text.strip():
            raise ValueError("No extractable text found in PDF")

        return extracted_text.strip()

    finally:
        document.close()

def extract_docx(file_path):

    document = Document(file_path)

    extracted_text = []

    for paragraph in document.paragraphs:
        if paragraph.text.strip():
            extracted_text.append(paragraph.text)

    if not extracted_text:
        raise ValueError("No extractable text found in DOCX")

    return "\n".join(extracted_text)
def extract_text(file_path):
    """
    Validates the file and automatically extracts its text.
    """

    validate_file(file_path)

    file_extension = file_path.lower().split(".")[-1]

    if file_extension == "txt":
        return extract_txt(file_path)

    elif file_extension == "pdf":
        return extract_pdf(file_path)

    elif file_extension == "docx":
        return extract_docx(file_path)
import os

def validate_file(file_path):
    """
    Validates uploaded files before processing.
    """

    if not os.path.exists(file_path):
        raise FileNotFoundError("File not found")

    allowed_extensions = (".txt", ".pdf", ".docx")

    if not file_path.lower().endswith(allowed_extensions):
        raise ValueError(
            "Unsupported file format. Only TXT, PDF and DOCX are supported."
        )

    if os.path.getsize(file_path) == 0:
        raise ValueError("The file is empty")

    return True
