import os
import sys

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.cache_service import get_chroma_client

def main():
    try:
        client = get_chroma_client()
        collections = client.list_collections()
        
        print(f"=== ChromaDB Status ===")
        print(f"Collections found: {len(collections)}")
        
        for coll_obj in collections:
            # Handle list_collections returning strings or Collection objects
            name = coll_obj.name if hasattr(coll_obj, "name") else coll_obj
            print(f"\nCollection: {name}")
            
            c = client.get_collection(name=name)
            count = c.count()
            print(f"Document count: {count}")
            
            if count > 0:
                print("Sample metadata:")
                try:
                    res = c.get(limit=1, include=["metadatas"])
                    if res and res["metadatas"]:
                        print(f"  {res['metadatas'][0]}")
                    else:
                        print("  No metadata found.")
                except Exception as e:
                    print(f"  Error fetching sample: {e}")
    except Exception as e:
        print(f"Error accessing ChromaDB: {e}")

if __name__ == "__main__":
    main()
