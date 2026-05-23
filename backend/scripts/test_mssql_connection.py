import sys
import pathlib

# Add backend root to sys.path dynamically
backend_root = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_root))

from app.connectors.mssql import _build_server_string, test_connection

def test_build_server_string_logic():
    print("Testing _build_server_string logic...")
    
    # 1. Named instance
    assert _build_server_string("localhost\\SQLEXPRESS", 1433) == "localhost\\SQLEXPRESS", "Failed on named instance"
    
    # 2. localhost + port
    assert _build_server_string("localhost", 1433) == "localhost,1433", "Failed on localhost + port"
    
    # 3. localhost:1433
    assert _build_server_string("localhost:1433", None) == "localhost,1433", "Failed on localhost:1433"
    
    # 4. raw IP addresses
    assert _build_server_string("127.0.0.1", 1433) == "127.0.0.1,1433", "Failed on raw IP + port"
    assert _build_server_string("192.168.1.100:1433", None) == "192.168.1.100,1433", "Failed on raw IP:port"
    
    print("✓ _build_server_string tests passed!")

def run_real_connection_test():
    print("\nTesting real MSSQL connection...")
    
    host = "localhost\\SQLEXPRESS"
    port = 1433
    database = "parseqri_db"
    username = "sa"
    password = "jay@123"
    
    print(f"Parameters: host='{host}', port={port}, database='{database}', username='{username}'")
    
    result = test_connection(
        host=host,
        port=port,
        database=database,
        username=username,
        password=password
    )
    
    if result.get("success"):
        print(f"✓ Connection successful! Latency: {result.get('latency_ms')} ms")
    else:
        print(f"✗ Connection failed!\nError:\n{result.get('message')}")

if __name__ == "__main__":
    print("=== MSSQL Connector Test ===")
    test_build_server_string_logic()
    run_real_connection_test()
