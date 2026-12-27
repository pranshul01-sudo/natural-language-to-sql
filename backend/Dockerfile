FROM python:3.14-slim

# Log lines appear at once instead of waiting in a buffer.
ENV PYTHONUNBUFFERED=1
WORKDIR /code

# Copied before the code, so that a code change does not install every package again.
COPY requirements.txt .
RUN pip install --no-cache-dir --root-user-action=ignore -r requirements.txt

COPY app ./app

# Not root: a break-in could then change neither the code nor the packages.
RUN useradd --system app
USER app

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
