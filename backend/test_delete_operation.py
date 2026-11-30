
from database.document_operations import save_document, delete_document, get_all_documents

print("--- DATABASE DELETE FUNCTION TEST ---")


# Create a temporary database record
document_id = save_document(
    filename="delete_test.txt",
    file_type="txt",
    file_path="test_path/delete_test.txt",
    extracted_text="This is a temporary document for deletion testing.",
)

if document_id:
    print("Temporary document ID:", document_id)

    # Delete the temporary record
    result = delete_document(document_id)

    if result:
        print("\nVerifying deletion...")

        documents = get_all_documents()

        if not any(doc["id"] == document_id for doc in documents):
            print("Deletion verified successfully!")
        else:
            print("Document still exists in database.")
else:
    print("Could not create temporary document.")
