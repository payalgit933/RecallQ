
from database.document_operations import search_documents

print("--- DOCUMENT SEARCH TEST ---")

keyword = input("Enter a keyword to search: ")

results = search_documents(keyword)

if results:
    print("\nMatching documents found:", len(results))

    for document in results:
        print("\nDocument ID:", document["id"])
        print("Filename:", document["filename"])
        print("File type:", document["file_type"])
        print("Matching document text:")
        print(document["extracted_text"])

else:
    print("\nNo matching documents found.")
