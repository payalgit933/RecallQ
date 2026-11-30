
from database.document_operations import get_all_documents

print("--- DOCUMENT RETRIEVAL TEST ---")

documents = get_all_documents()

if documents:
    for document in documents:
        print("\nDocument ID:", document["id"])
        print("Filename:", document["filename"])
        print("File type:", document["file_type"])
        print("File path:", document["file_path"])
        print("Uploaded at:", document["uploaded_at"])
        print("Extracted text:", document["extracted_text"])

else:
    print("No documents found.")
