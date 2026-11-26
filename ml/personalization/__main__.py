"""Write the personalization inspection when this module is run."""

from pathlib import Path

from personalization.inspect import inspect_personalization_data, write_inspection

DESTINATION = (
    Path(__file__).resolve().parents[1] / "artifacts" / "personalization" / "inspection.json"
)


def main() -> None:
    payload = inspect_personalization_data()
    write_inspection(DESTINATION, payload)
    database = payload["database"]
    if database["connected"]:
        print("connected")
        print(DESTINATION)
        return
    print(database["reason"])
    print(DESTINATION)


if __name__ == "__main__":
    main()
