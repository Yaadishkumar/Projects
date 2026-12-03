"""
accounts app – custom User model with role field.

Design decision: We extend AbstractUser (not AbstractBaseUser) to keep
Django's built-in auth machinery (password hashing, groups, permissions)
while adding a role field for our four application roles.
"""
