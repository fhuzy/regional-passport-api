from fastapi import FastAPI


app = FastAPI(title="Мини-паспорт региона")


@app.get("/health", summary="Проверка работы сервиса")
async def health() -> dict[str, str]:
    # Этот маршрут позволяет проверить запуск сервиса без загрузки данных.
    return {"status": "ok"}
