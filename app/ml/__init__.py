"""Machine-learning building blocks for demand forecasting.

This package holds pure, side-effect-free functions: they take plain numeric
history in and return numbers out. Database access and tenant scoping stay in
the service layer, which keeps the models testable without a database.
"""
