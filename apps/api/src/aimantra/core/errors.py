"""Errors a domain service raises for the API to turn into a clear response."""

from __future__ import annotations


class AppError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
