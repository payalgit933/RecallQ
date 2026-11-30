from database.db_connection import get_connection

print("--- MYSQL CONNECTION TEST ---")
connection = get_connection()

if connection:
    print("MySQL connection successful!")

    cursor = connection.cursor()
    cursor.execute("SELECT DATABASE(), VERSION()")

    result = cursor.fetchone()
    print("Database:", result[0])
    print("Version:", result[1])

    cursor.close()
    connection.close()

    print("Connection closed successfully.")

else:
    print("MySQL connection failed.")