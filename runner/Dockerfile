FROM python:3.12-slim
COPY requirements.txt /runtime/
RUN pip install --no-cache-dir --only-binary=:all: -r /runtime/requirements.txt
COPY entrypoint.py /runtime/
COPY recipes/ /runtime/runner/recipes/
ENV HOME=/work TMPDIR=/work MPLCONFIGDIR=/work/mpl OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
WORKDIR /work
USER 10001:10001
ENTRYPOINT ["python","-IB","/runtime/entrypoint.py"]
