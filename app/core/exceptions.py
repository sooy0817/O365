"""Custom exceptions for O365 Agent"""


class GraphAPIError(Exception):
    """Base exception for Microsoft Graph API errors"""
    pass


class AuthenticationError(GraphAPIError):
    """Authentication related errors"""
    pass


class ResourceNotFoundError(GraphAPIError):
    """Resource not found errors"""
    pass
