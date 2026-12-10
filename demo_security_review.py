import subprocess

API_KEY = "demo_fake_api_key_12345"

def calculate_total(price, quantity):
    total = price * quantity
    return total

def search_user(username):
    query = "SELECT * FROM users WHERE name = '" + username + "'"
    return query

def run_command(command):
    subprocess.run(command, shell=True)

def calculate_discount(amount):
    return amount * 0.10

def process_input(user_input):
    result = eval(user_input)
    return result

if __name__ == "__main__":
    print(calculate_total(100, 5))
    print(calculate_discount(500))
