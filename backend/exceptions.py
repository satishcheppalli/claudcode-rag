"""Typed application exceptions for the RAG platform.

Three-tier error classification:
  TIER 1 — User error (4xx): clear actionable message.
  TIER 2 — Transient/service error (503): "try again shortly".
  TIER 3 — Application error (500): generic "something went wrong".
"""


class AppException(Exception):
    def __init__(self, message: str, status_code: int = 500,
                 internal_detail: str = None):
        self.message = message
        self.status_code = status_code
        self.internal_detail = internal_detail or message
        super().__init__(self.message)


class TeamNotFoundException(AppException):
    def __init__(self, team: str):
        super().__init__(
            message=f"Team '{team}' was not found. Please check the URL and try again.",
            status_code=404,
            internal_detail=f"Team '{team}' not in configured teams list")


class TeamAlreadyExistsException(AppException):
    def __init__(self, slug: str):
        super().__init__(
            message=f"A team with slug '{slug}' already exists. Please choose a different name.",
            status_code=409)


class TeamDisabledException(AppException):
    def __init__(self, team: str):
        super().__init__(
            message="This team is temporarily unavailable. Please contact your administrator.",
            status_code=403)


class AdminAuthenticationException(AppException):
    def __init__(self):
        super().__init__(
            message="Incorrect admin password. Please try again.",
            status_code=401)


class AdminTokenExpiredException(AppException):
    def __init__(self):
        super().__init__(
            message="Your admin session has expired. Please sign in again.",
            status_code=401)


class AdminTokenInvalidException(AppException):
    def __init__(self):
        super().__init__(
            message="Invalid admin token. Please sign in again.",
            status_code=401)


class AuthenticationException(AppException):
    def __init__(self):
        super().__init__(
            message="Incorrect password. Please try again.",
            status_code=401)


class TokenExpiredException(AppException):
    def __init__(self):
        super().__init__(
            message="Your session has expired. Please log in again.",
            status_code=401)


class TokenInvalidException(AppException):
    def __init__(self):
        super().__init__(
            message="Your session is invalid. Please log in again.",
            status_code=401)


class TokenTeamMismatchException(AppException):
    def __init__(self):
        super().__init__(
            message="You don't have permission to perform this action for this team.",
            status_code=403)


class SessionInvalidatedException(AppException):
    def __init__(self):
        super().__init__(
            message="Your session has been invalidated by an administrator. Please log in again.",
            status_code=401)


class RateLimitException(AppException):
    def __init__(self, wait_minutes: int = 15):
        super().__init__(
            message=f"Too many failed attempts. Please wait {wait_minutes} minutes and try again.",
            status_code=429)


class AdminLockoutException(AppException):
    def __init__(self):
        super().__init__(
            message="Too many failed attempts. Your access has been temporarily locked for 1 hour. Please contact your system administrator.",
            status_code=429)


class UnsupportedFileTypeException(AppException):
    def __init__(self, filename: str, ext: str):
        super().__init__(
            message=f"'{filename}' cannot be uploaded. The file type '{ext}' is not supported. Supported types: PDF, DOCX, DOC, PPTX, PPT, JPG, JPEG, PNG, GIF, BMP, TIFF, SVG.",
            status_code=400)


class DuplicateFileException(AppException):
    def __init__(self, filename: str):
        super().__init__(
            message=f"'{filename}' already exists for this team. Please delete the existing file first, or rename your file before uploading.",
            status_code=409)


class FileTooLargeException(AppException):
    def __init__(self, filename: str, max_mb: int):
        super().__init__(
            message=f"'{filename}' is too large. Maximum file size is {max_mb} MB. Please compress or split the file.",
            status_code=413)


class ExtractionException(AppException):
    def __init__(self, filename: str, reason: str = ""):
        detail = "password-protected" if "password" in reason.lower() else "corrupted or unreadable"
        super().__init__(
            message=f"We couldn't read the content of '{filename}'. The file may be {detail}. Please try a different file.",
            status_code=422)


class SearchServiceException(AppException):
    def __init__(self, operation: str = "search"):
        super().__init__(
            message="Our search service is temporarily unavailable. Please try again in a moment.",
            status_code=503,
            internal_detail=f"Azure AI Search error during {operation}")


class StorageServiceException(AppException):
    def __init__(self, operation: str = "storage"):
        super().__init__(
            message="Our file storage service is temporarily unavailable. Please try again in a moment.",
            status_code=503,
            internal_detail=f"Azure Blob Storage error: {operation}")


class OpenAIServiceException(AppException):
    def __init__(self, operation: str = "AI processing"):
        super().__init__(
            message="Our AI service is temporarily unavailable. Please try again in a moment.",
            status_code=503,
            internal_detail=f"Azure OpenAI error: {operation}")


class KeyVaultException(AppException):
    def __init__(self, detail: str = ""):
        super().__init__(
            message="A configuration error occurred. Please contact your administrator.",
            status_code=500,
            internal_detail=f"Azure Key Vault access failed: {detail}")


class AnalyticsException(AppException):
    def __init__(self, operation: str = "analytics"):
        super().__init__(
            message="Analytics recording is temporarily unavailable. Your request will still be processed normally.",
            status_code=200,
            internal_detail=f"Azure Table Storage error: {operation}")


class TopSearchesException(AppException):
    def __init__(self):
        super().__init__(
            message="Top searches temporarily unavailable.",
            status_code=200,
            internal_detail="ragtopsearches table query failed")


class InvalidSlugException(AppException):
    def __init__(self):
        super().__init__(
            message="Team slug must be 2-30 characters: lowercase letters, numbers, and hyphens only. Cannot start or end with a hyphen. Examples: 'finance', 'hr-team', 'asset2'.",
            status_code=400)


class InvalidPasswordException(AppException):
    def __init__(self):
        super().__init__(
            message="Password must be at least 8 characters and contain at least one uppercase letter, one lowercase letter, and one number.",
            status_code=400)


class PasswordMismatchException(AppException):
    def __init__(self):
        super().__init__(
            message="Passwords do not match. Please try again.",
            status_code=400)


class TeamRenameException(AppException):
    def __init__(self, stage: str):
        super().__init__(
            message="Team rename encountered an error and could not complete. The original team has been preserved. Please check the admin audit log for details and contact your administrator.",
            status_code=500,
            internal_detail=f"Rename failed at stage: {stage}")


class MissingFieldException(AppException):
    def __init__(self, field_name: str, friendly_name: str):
        super().__init__(
            message=f"'{friendly_name}' is required. Please fill in this field and try again.",
            status_code=400)


class InvalidInputException(AppException):
    def __init__(self, message: str):
        super().__init__(message=message, status_code=400)


class QueryNormalisationException(AppException):
    def __init__(self):
        super().__init__(
            message="Could not process this query for tracking. Your search will still be processed normally.",
            status_code=200)
