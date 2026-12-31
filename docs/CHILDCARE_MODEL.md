# The local AI model of the childcare journal

A model on your home computer turns what you write in the childcare journal into entries. You check them before they are saved. [Specification](../specs/143-childcare-local-model/spec.md).

## Switch the model

Sign in as an administrator and open **AI model settings**.

- **Use** changes the model at once.
- **Test** tries a model on three invented sentences first. The first test can take a minute or two while the model is loaded.
- **No AI, simple rules only** turns it off.

## Add a model

On the home computer: `ollama pull <name>`. Then press **Reload the list**. Cloud models never appear. If you pull a newer version of the model in use, choose it again.

## After restoring a backup

The simple rules read until you choose the model again in the settings.

## Compare models

This takes a few minutes for each model. It writes and chooses nothing.

```sh
cd backend
uv run --locked python ../scripts/childcare-model-check.py --runs 2
```

Look at **WRONG** first: it counts entries that were ready to save and not what was written. Then look at the time.

## Turn it on (operator)

Off by default. It needs the owner's approval first. Ollama must be running on the home computer.

```sh
BUTLER_CHILDCARE_MODEL_ENABLED=true docker compose --env-file .env -f infra/core/compose.yml \
  -f infra/core/childcare-model.override.yml --profile childcare-model up -d
```

Keep the other override files of the installation in the same command. To keep it on, put the variable in `.env`. No model is chosen until the administrator chooses one.

## When it does not answer

The journal keeps working with the simple rules and says why. "Ollama could not be reached" in the settings means that Ollama is not running, or that it does not accept connections from Docker.
