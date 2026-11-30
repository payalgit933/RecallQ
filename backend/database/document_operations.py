
import mysql.connector
from .db_connection import get_connection


def save_document(filename, file_type, file_path, extracted_text,
                  password=None, stored_name=None):
    """Save document details and extracted text into MySQL."""

    connection = get_connection(password)

    if connection is None:
        return None

    cursor = None

    try:
        cursor = connection.cursor()

        query = """
            INSERT INTO documents
            (filename, file_type, file_path, extracted_text, stored_name)
            VALUES (%s, %s, %s, %s, %s)
        """

        values = (
            filename,
            file_type,
            file_path,
            extracted_text,
            stored_name
        )

        cursor.execute(query, values)
        connection.commit()

        print("Document saved successfully!")
        return cursor.lastrowid

    except mysql.connector.Error as error:
        connection.rollback()
        print("Database error:", error)
        return None

    finally:
        if cursor:
            cursor.close()
        connection.close()


def get_all_documents(password=None):
    """Retrieve all saved documents from MySQL."""

    connection = get_connection(password)

    if connection is None:
        return []

    cursor = None

    try:
        cursor = connection.cursor(dictionary=True)

        query = """
            SELECT id, filename, file_type, file_path,
                   extracted_text, stored_name, uploaded_at
            FROM documents
            ORDER BY uploaded_at DESC
        """

        cursor.execute(query)
        return cursor.fetchall()

    except mysql.connector.Error as error:
        print("Database error:", error)
        return []

    finally:
        if cursor:
            cursor.close()
        connection.close()


def delete_document(document_id, password=None):
    """Delete a document using its MySQL ID."""

    connection = get_connection(password)

    if connection is None:
        return False

    cursor = None

    try:
        cursor = connection.cursor()
        cursor.execute(
            "DELETE FROM documents WHERE id = %s",
            (document_id,)
        )
        connection.commit()

        return cursor.rowcount > 0

    except mysql.connector.Error as error:
        connection.rollback()
        print("Database error:", error)
        return False

    finally:
        if cursor:
            cursor.close()
        connection.close()


def delete_document_by_stored_name(stored_name, password=None):
    """Delete a document using its RecallQ unique stored name."""

    connection = get_connection(password)

    if connection is None:
        return False

    cursor = None

    try:
        cursor = connection.cursor()

        cursor.execute(
            "DELETE FROM documents WHERE stored_name = %s",
            (stored_name,)
        )
        connection.commit()

        return True

    except mysql.connector.Error as error:
        connection.rollback()
        print("Database error:", error)
        return False

    finally:
        if cursor:
            cursor.close()
        connection.close()


def search_documents(keyword, password=None):
    """Search for a keyword inside stored document text."""

    if not keyword or not keyword.strip():
        return []

    connection = get_connection(password)

    if connection is None:
        return []

    cursor = None

    try:
        cursor = connection.cursor(dictionary=True)

        query = """
            SELECT id, filename, file_type, file_path,
                   extracted_text, stored_name, uploaded_at
            FROM documents
            WHERE extracted_text LIKE %s
            ORDER BY uploaded_at DESC
        """

        cursor.execute(query, (f"%{keyword.strip()}%",))
        return cursor.fetchall()

    except mysql.connector.Error as error:
        print("Database error:", error)
        return []

    finally:
        if cursor:
            cursor.close()
        connection.close()
