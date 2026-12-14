import duckdb

con = duckdb.connect()
con.execute("CREATE VIEW p AS SELECT * FROM 'jabodetabek_places.parquet'")

for name, type_, *_ in con.execute("DESCRIBE p").fetchall():
    print(f"{name}: {type_[:200]}")

print("\nSample basic_category values:")
try:
    for row in con.execute("""
        SELECT basic_category, count(*) c FROM p
        GROUP BY 1 ORDER BY c DESC LIMIT 25
    """).fetchall():
        print(" ", row)
except Exception as e:
    print("  no basic_category:", e)