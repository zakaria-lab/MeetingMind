# Commande de démarrage du serveur MLflow hébergé (web app meetingmind-mlflow-clkjv,
# image ghcr.io/mlflow/mlflow:v3.19.0). mlops/deployer_serveur_mlflow.py dépose ce fichier sur
# /home/mlflow/demarrage.sh ; la commande de démarrage de l'App Service est « sh /home/mlflow/demarrage.sh ».
# Aucun secret ici : MLFLOW_ADMIN_PASSWORD et MLFLOW_FLASK_SERVER_SECRET_KEY sont des
# paramètres de l'App Service.
# Mémoire : sans MLFLOW_SERVER_ENABLE_JOB_EXECUTION=false (paramètre de l'App Service), MLflow 3.19
# lance des exécuteurs de tâches GenAI inutiles ici (mesuré : 1,85 Go contre 0,4 Go sans eux).
set -e
test -n "$MLFLOW_ADMIN_PASSWORD" || (echo "MLFLOW_ADMIN_PASSWORD manquant : serveur non démarré" && exit 1)
pip install --only-binary :all: --no-cache-dir --disable-pip-version-check -q "Flask-WTF<2"
mkdir -p /home/mlflow/artifacts
printf "[mlflow]\ndefault_permission = READ\ndatabase_uri = sqlite:////home/mlflow/basic_auth.db\nadmin_username = %s\nadmin_password = %s\nauthorization_function = mlflow.server.auth:authenticate_request_basic_auth\n" "$MLFLOW_ADMIN_USER" "$MLFLOW_ADMIN_PASSWORD" > /tmp/auth.ini
export MLFLOW_AUTH_CONFIG_PATH=/tmp/auth.ini
exec mlflow server --host 0.0.0.0 --port 5000 --workers 1 --backend-store-uri sqlite:////home/mlflow/mlflow.db --artifacts-destination /home/mlflow/artifacts --serve-artifacts --app-name basic-auth --allowed-hosts "meetingmind-mlflow-clkjv.azurewebsites.net,localhost:*,127.0.0.1:*"
