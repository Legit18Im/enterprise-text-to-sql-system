import pytest
from app.utils.sql_security import is_safe_sql

def test_safe_queries():
    assert is_safe_sql("SELECT * FROM users") is True
    assert is_safe_sql("WITH cte AS (SELECT 1) SELECT * FROM cte") is True
    assert is_safe_sql("SELECT COUNT(*) FROM sales GROUP BY region") is True
    assert is_safe_sql("select id, name from public.users") is True
    assert is_safe_sql("SELECT 'drop table users'") is True
    assert is_safe_sql('SELECT "drop" FROM users') is True

def test_unsafe_queries():
    assert is_safe_sql("DROP TABLE users") is False
    assert is_safe_sql("DELETE FROM users WHERE id = 1") is False
    assert is_safe_sql("UPDATE users SET name = 'admin'") is False
    assert is_safe_sql("INSERT INTO users VALUES (1, 'test')") is False
    assert is_safe_sql("ALTER TABLE users ADD COLUMN age INT") is False
    assert is_safe_sql("TRUNCATE TABLE users") is False
    assert is_safe_sql("EXEC sp_executesql N'SELECT 1'") is False
    assert is_safe_sql("MERGE INTO users USING ...") is False
    assert is_safe_sql("CREATE TABLE new_table (id INT)") is False
    
def test_trick_queries():
    assert is_safe_sql("SELECT * FROM users; DROP TABLE users;") is False
    assert is_safe_sql("SELECT * FROM users; -- DROP TABLE users") is True
    assert is_safe_sql("SELECT * FROM users /* DROP TABLE users */") is True
    assert is_safe_sql("SELECT /* some comment */ * FROM users") is True
    assert is_safe_sql("S\nE\nL\nE\nC\nT * FROM users; \n\n DROP TABLE x") is False

if __name__ == "__main__":
    pytest.main(["-v", __file__])
