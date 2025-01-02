from celery import Celery
broker = 'redis://localhost:6379/0'
backend = 'redis://localhost:6379/0'

app = Celery('vms', broker=broker, backend=backend)

@app.task
def add(x, y):
    return x + y