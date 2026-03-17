from werkzeug.security import generate_password_hash

password = "12345"   # your new password
hash_value = generate_password_hash(password)
print(hash_value)
