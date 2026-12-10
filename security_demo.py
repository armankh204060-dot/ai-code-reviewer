import sqlite3
import subprocess

# Demo: hardcoded credentials
API_KEY = "my_secret_api_key_12345"
password = "admin123"

def get_user(username):
    connection = sqlite3.connect("users.db")
    cursor = connection.cursor()

    # Potential SQL injection
    query = "SELECT * FROM users WHERE name = '" + username + "'"
    cursor.execute(query)

    return cursor.fetchall()


def calculate_result(user_input):
    # Unsafe dynamic execution
    result = eval(user_input)
    return result


def execute_command(command):
    # Unsafe shell execution
    subprocess.run(command, shell=True)


def calculate_average(numbers):
    total = 0
    for number in numbers:
        total += number

    return total / len(numbers)


if __name__ == "__main__":
    print(calculate_average([10, 20, 30]))
