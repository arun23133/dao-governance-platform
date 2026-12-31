class DaoError(Exception):
    status = 400


class ValidationError(DaoError):
    status = 422


class NotFoundError(DaoError):
    status = 404


class ConflictError(DaoError):
    status = 409
