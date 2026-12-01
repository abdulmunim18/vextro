"""Integration tests for SME sales CSV import APIs."""

from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier
from time import sleep
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.organization import Organization
from app.models.sales_import import SalesImport
from app.models.sales_record import SalesRecord
from app.services.sales_service import SalesService


TEST_PASSWORD = "StrongPassword123!"

ORGANIZATIONS_ENDPOINT = (
    "/api/v1/sme/organizations"
)


def unique_email(
    prefix: str,
) -> str:
    """Generate a unique test email address."""

    return (
        f"{prefix}-{uuid4().hex}@example.com"
    )


def register_and_login(
    client: TestClient,
    *,
    account_type: str,
    prefix: str,
) -> dict[str, str]:
    """Register one user and return authorization headers."""

    email = unique_email(prefix)

    register_response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": (
                f"{account_type.title()} Sales Test User"
            ),
            "email": email,
            "password": TEST_PASSWORD,
            "account_type": account_type,
        },
    )

    assert register_response.status_code == 202
    verify_response = client.post(
        "/api/v1/auth/verify-email",
        json={"email": email, "otp": "123456"},
    )
    assert verify_response.status_code == 201

    login_response = client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": TEST_PASSWORD,
        },
    )

    assert login_response.status_code == 200

    access_token = login_response.json()[
        "access_token"
    ]

    return {
        "Authorization": (
            f"Bearer {access_token}"
        ),
    }


@pytest.fixture
def sales_context(
    client: TestClient,
    database_session: Session,
) -> Generator[
    dict[str, object],
    None,
    None,
]:
    """Create an SME organization and business product."""

    token = uuid4().hex[:10]

    headers = register_and_login(
        client,
        account_type="sme",
        prefix=f"sales-sme-{token}",
    )

    organization_response = client.post(
        ORGANIZATIONS_ENDPOINT,
        headers=headers,
        json={
            "name": (
                f"Sales Test Organization {token}"
            ),
            "industry": "Mobile Retail",
        },
    )

    assert organization_response.status_code == 201

    organization = organization_response.json()

    organization_id = int(
        organization["id"],
    )

    sku = f"PHONE-{token}".upper()

    products_endpoint = (
        f"{ORGANIZATIONS_ENDPOINT}/"
        f"{organization_id}/products"
    )

    product_response = client.post(
        products_endpoint,
        headers=headers,
        json={
            "name": (
                f"Sales Test Phone {token}"
            ),
            "sku": sku,
            "cost_price": 100000,
            "selling_price": 125000,
            "currency": "PKR",
            "stock_level": 25,
            "reorder_level": 5,
        },
    )

    assert product_response.status_code == 201

    product = product_response.json()

    context = {
        "headers": headers,
        "organization_id": organization_id,
        "organization": organization,
        "business_product_id": int(
            product["id"],
        ),
        "sku": sku,
        "imports_endpoint": (
            f"{ORGANIZATIONS_ENDPOINT}/"
            f"{organization_id}/sales/imports"
        ),
    }

    yield context

    database_session.rollback()

    import_ids = select(
        SalesImport.id,
    ).where(
        SalesImport.organization_id
        == organization_id,
    )

    database_session.execute(
        delete(SalesRecord).where(
            SalesRecord.sales_import_id.in_(
                import_ids,
            ),
        ),
    )

    database_session.execute(
        delete(SalesImport).where(
            SalesImport.organization_id
            == organization_id,
        ),
    )

    database_session.execute(
        delete(Organization).where(
            Organization.id == organization_id,
        ),
    )

    database_session.commit()


def test_sales_import_routes_require_authentication_and_role(
    client: TestClient,
) -> None:
    """Block unauthenticated and Consumer import requests."""

    endpoint = (
        f"{ORGANIZATIONS_ENDPOINT}/"
        "1/sales/imports"
    )

    csv_content = (
        "sku,sale_date,quantity,unit_price,currency\n"
        "PHONE-001,2026-08-01,1,1000,PKR\n"
    )

    no_token_response = client.post(
        endpoint,
        files={
            "file": (
                "sales.csv",
                csv_content.encode("utf-8"),
                "text/csv",
            ),
        },
    )

    assert no_token_response.status_code == 401

    consumer_headers = register_and_login(
        client,
        account_type="consumer",
        prefix="sales-consumer-block",
    )

    consumer_response = client.post(
        endpoint,
        headers=consumer_headers,
        files={
            "file": (
                "sales.csv",
                csv_content.encode("utf-8"),
                "text/csv",
            ),
        },
    )

    assert consumer_response.status_code == 403

    assert (
        consumer_response.json()["detail"]["code"]
        == "ROLE_NOT_ALLOWED"
    )


def test_sme_can_import_and_read_valid_sales_csv(
    client: TestClient,
    database_session: Session,
    sales_context: dict[str, object],
) -> None:
    """Import valid rows and retrieve persisted records."""

    headers = sales_context["headers"]
    imports_endpoint = sales_context[
        "imports_endpoint"
    ]
    sku = str(
        sales_context["sku"],
    )

    assert isinstance(headers, dict)
    assert isinstance(imports_endpoint, str)

    csv_content = "\n".join(
        [
            (
                "sku,sale_date,quantity,"
                "unit_price,currency"
            ),
            (
                f"{sku},2026-08-01,"
                "2,125000,PKR"
            ),
            (
                f"{sku},2026-08-02,"
                "1,125000.00,PKR"
            ),
        ],
    )

    import_response = client.post(
        imports_endpoint,
        headers=headers,
        files={
            "file": (
                "valid-sales.csv",
                csv_content.encode("utf-8"),
                "text/csv",
            ),
        },
    )

    assert import_response.status_code == 201

    import_result = import_response.json()

    assert import_result["row_errors"] == []

    sales_import = import_result[
        "sales_import"
    ]

    assert sales_import["status"] == "completed"
    assert sales_import["total_rows"] == 2
    assert sales_import["accepted_rows"] == 2
    assert sales_import["rejected_rows"] == 0
    assert sales_import["error_message"] is None
    assert sales_import["completed_at"] is not None

    sales_import_id = int(
        sales_import["id"],
    )

    list_response = client.get(
        imports_endpoint,
        headers=headers,
        params={
            "page": 1,
            "page_size": 10,
        },
    )

    assert list_response.status_code == 200

    list_data = list_response.json()

    assert list_data["total"] == 1
    assert list_data["total_pages"] == 1

    assert list_data["items"][0]["id"] == (
        sales_import_id
    )

    detail_response = client.get(
        f"{imports_endpoint}/{sales_import_id}",
        headers=headers,
    )

    assert detail_response.status_code == 200

    assert detail_response.json()["status"] == (
        "completed"
    )

    records_response = client.get(
        (
            f"{imports_endpoint}/"
            f"{sales_import_id}/records"
        ),
        headers=headers,
        params={
            "page": 1,
            "page_size": 20,
        },
    )

    assert records_response.status_code == 200

    records_data = records_response.json()

    assert records_data["total"] == 2
    assert records_data["total_pages"] == 1
    assert len(records_data["items"]) == 2

    records_by_row = {
        item["source_row_number"]: item
        for item in records_data["items"]
    }

    assert set(records_by_row) == {
        2,
        3,
    }

    assert records_by_row[2][
        "total_revenue"
    ] == "250000.00"

    assert records_by_row[3][
        "total_revenue"
    ] == "125000.00"

    database_session.expire_all()

    stored_import = database_session.scalar(
        select(SalesImport).where(
            SalesImport.id == sales_import_id,
        ),
    )

    assert stored_import is not None
    assert stored_import.status == "completed"
    assert stored_import.accepted_rows == 2

    stored_record_count = database_session.scalar(
        select(
            func.count(SalesRecord.id),
        ).where(
            SalesRecord.sales_import_id
            == sales_import_id,
        ),
    )

    assert int(stored_record_count or 0) == 2

    product_id = int(
        sales_context["business_product_id"],
    )
    organization_id = int(
        sales_context["organization_id"],
    )
    delete_response = client.delete(
        (
            f"{ORGANIZATIONS_ENDPOINT}/"
            f"{organization_id}/products/{product_id}"
        ),
        headers=headers,
    )

    assert delete_response.status_code == 409
    assert delete_response.json()["detail"] == (
        "This product has sales history and cannot be "
        "deleted. Deactivate it instead."
    )


def test_sales_import_returns_row_validation_errors(
    client: TestClient,
    sales_context: dict[str, object],
) -> None:
    """Accept valid rows and report rejected CSV rows."""

    headers = sales_context["headers"]
    imports_endpoint = sales_context[
        "imports_endpoint"
    ]
    sku = str(
        sales_context["sku"],
    )

    assert isinstance(headers, dict)
    assert isinstance(imports_endpoint, str)

    csv_content = "\n".join(
        [
            (
                "sku,sale_date,quantity,"
                "unit_price,currency"
            ),
            (
                f"{sku},2026-08-01,"
                "1,125000,PKR"
            ),
            (
                "UNKNOWN-SKU,2026-08-02,"
                "1,1000,PKR"
            ),
            (
                f"{sku},not-a-date,"
                "0,-5,USD"
            ),
        ],
    )

    response = client.post(
        imports_endpoint,
        headers=headers,
        files={
            "file": (
                "mixed-sales.csv",
                csv_content.encode("utf-8"),
                "text/csv",
            ),
        },
    )

    assert response.status_code == 201

    result = response.json()

    sales_import = result[
        "sales_import"
    ]

    assert sales_import["status"] == (
        "completed_with_errors"
    )

    assert sales_import["total_rows"] == 3
    assert sales_import["accepted_rows"] == 1
    assert sales_import["rejected_rows"] == 2

    row_errors = result["row_errors"]

    assert any(
        error["row_number"] == 3
        and error["field"] == "sku"
        and "No active business product" in (
            error["message"]
        )
        for error in row_errors
    )

    fourth_row_fields = {
        error["field"]
        for error in row_errors
        if error["row_number"] == 4
    }

    assert fourth_row_fields == {
        "sale_date",
        "quantity",
        "unit_price",
        "currency",
    }

    sales_import_id = int(
        sales_import["id"],
    )

    records_response = client.get(
        (
            f"{imports_endpoint}/"
            f"{sales_import_id}/records"
        ),
        headers=headers,
    )

    assert records_response.status_code == 200
    assert records_response.json()["total"] == 1


def test_sales_import_rejects_missing_headers(
    client: TestClient,
    sales_context: dict[str, object],
) -> None:
    """Reject malformed headers before creating an import."""

    headers = sales_context["headers"]
    imports_endpoint = sales_context[
        "imports_endpoint"
    ]
    sku = str(
        sales_context["sku"],
    )

    assert isinstance(headers, dict)
    assert isinstance(imports_endpoint, str)

    csv_content = "\n".join(
        [
            "sku,sale_date,quantity",
            f"{sku},2026-08-01,2",
        ],
    )

    response = client.post(
        imports_endpoint,
        headers=headers,
        files={
            "file": (
                "missing-column.csv",
                csv_content.encode("utf-8"),
                "text/csv",
            ),
        },
    )

    assert response.status_code == 422

    detail = response.json()["detail"]

    assert detail["message"] == (
        "The CSV is missing required columns."
    )

    assert detail["missing_columns"] == [
        "unit_price",
    ]

    list_response = client.get(
        imports_endpoint,
        headers=headers,
    )

    assert list_response.status_code == 200
    assert list_response.json()["total"] == 0


def test_another_sme_cannot_access_sales_import(
    client: TestClient,
    sales_context: dict[str, object],
) -> None:
    """Hide one SME sales import from another SME."""

    owner_headers = sales_context["headers"]
    imports_endpoint = sales_context[
        "imports_endpoint"
    ]
    sku = str(
        sales_context["sku"],
    )

    assert isinstance(owner_headers, dict)
    assert isinstance(imports_endpoint, str)

    csv_content = "\n".join(
        [
            (
                "sku,sale_date,quantity,"
                "unit_price,currency"
            ),
            (
                f"{sku},2026-08-01,"
                "1,125000,PKR"
            ),
        ],
    )

    import_response = client.post(
        imports_endpoint,
        headers=owner_headers,
        files={
            "file": (
                "private-sales.csv",
                csv_content.encode("utf-8"),
                "text/csv",
            ),
        },
    )

    assert import_response.status_code == 201

    sales_import_id = int(
        import_response.json()[
            "sales_import"
        ]["id"],
    )

    other_headers = register_and_login(
        client,
        account_type="sme",
        prefix="other-sales-sme",
    )

    detail_response = client.get(
        f"{imports_endpoint}/{sales_import_id}",
        headers=other_headers,
    )

    assert detail_response.status_code == 404

    assert detail_response.json()["detail"] == (
        "The requested organization was not found."
    )

    records_response = client.get(
        (
            f"{imports_endpoint}/"
            f"{sales_import_id}/records"
        ),
        headers=other_headers,
    )

    assert records_response.status_code == 404
def test_sales_analytics_returns_correct_totals_and_trends(
    client: TestClient,
    sales_context: dict[str, object],
) -> None:
    """Aggregate revenue, units, trends and product performance."""

    headers = sales_context["headers"]
    organization_id = int(
        sales_context["organization_id"],
    )
    first_sku = str(
        sales_context["sku"],
    )

    products_endpoint = (
        f"{ORGANIZATIONS_ENDPOINT}/"
        f"{organization_id}/products"
    )

    second_product_response = client.post(
        products_endpoint,
        headers=headers,
        json={
            "name": "Analytics Test Phone 2",
            "sku": (
                f"{first_sku}-SECOND"
            ),
            "cost_price": 40,
            "selling_price": 50,
            "currency": "PKR",
            "stock_level": 30,
            "reorder_level": 5,
        },
    )

    assert second_product_response.status_code == 201

    second_product = (
        second_product_response.json()
    )

    second_sku = second_product["sku"]

    csv_content = (
        "sku,sale_date,quantity,unit_price,currency\n"
        f"{first_sku},2026-08-01,2,100,PKR\n"
        f"{first_sku},2026-08-02,1,150,PKR\n"
        f"{second_sku},2026-08-02,3,50,PKR\n"
    )

    import_response = client.post(
        sales_context["imports_endpoint"],
        headers=headers,
        files={
            "file": (
                "analytics-sales.csv",
                csv_content,
                "text/csv",
            ),
        },
    )

    assert import_response.status_code == 201

    import_payload = import_response.json()

    assert (
        import_payload["sales_import"]["accepted_rows"]
        == 3
    )
    assert (
        import_payload["sales_import"]["rejected_rows"]
        == 0
    )

    analytics_endpoint = (
        f"{ORGANIZATIONS_ENDPOINT}/"
        f"{organization_id}/sales/analytics"
    )

    response = client.get(
        analytics_endpoint,
        headers=headers,
    )

    assert response.status_code == 200

    payload = response.json()

    assert payload["organization_id"] == organization_id
    assert payload["currency"] == "PKR"
    assert payload["start_date"] is None
    assert payload["end_date"] is None

    summary = payload["summary"]

    assert float(summary["total_revenue"]) == 500.0
    assert summary["total_units_sold"] == 6
    assert summary["total_sales_records"] == 3
    assert summary["products_sold"] == 2

    assert round(
        float(summary["average_selling_price"]),
        2,
    ) == 83.33

    trend = payload["revenue_trend"]

    assert len(trend) == 2

    assert trend[0]["sale_date"] == "2026-08-01"
    assert float(trend[0]["revenue"]) == 200.0
    assert trend[0]["units_sold"] == 2
    assert trend[0]["sales_records"] == 1

    assert trend[1]["sale_date"] == "2026-08-02"
    assert float(trend[1]["revenue"]) == 300.0
    assert trend[1]["units_sold"] == 4
    assert trend[1]["sales_records"] == 2

    products = payload["product_performance"]

    assert len(products) == 2

    assert products[0]["sku"] == first_sku
    assert float(products[0]["revenue"]) == 350.0
    assert products[0]["units_sold"] == 3
    assert products[0]["sales_records"] == 2

    assert round(
        float(
            products[0][
                "average_selling_price"
            ],
        ),
        2,
    ) == 116.67

    assert products[1]["sku"] == second_sku
    assert float(products[1]["revenue"]) == 150.0
    assert products[1]["units_sold"] == 3
    assert products[1]["sales_records"] == 1

    assert round(
        float(
            products[1][
                "average_selling_price"
            ],
        ),
        2,
    ) == 50.0


def test_sales_analytics_supports_date_filtering(
    client: TestClient,
    sales_context: dict[str, object],
) -> None:
    """Filter organization analytics by inclusive dates."""

    headers = sales_context["headers"]
    organization_id = int(
        sales_context["organization_id"],
    )
    sku = str(
        sales_context["sku"],
    )

    csv_content = (
        "sku,sale_date,quantity,unit_price,currency\n"
        f"{sku},2026-08-01,1,100,PKR\n"
        f"{sku},2026-08-02,2,200,PKR\n"
        f"{sku},2026-08-03,3,300,PKR\n"
    )

    response = client.post(
        sales_context["imports_endpoint"],
        headers=headers,
        files={
            "file": (
                "analytics-date-filter.csv",
                csv_content,
                "text/csv",
            ),
        },
    )

    assert response.status_code == 201

    analytics_endpoint = (
        f"{ORGANIZATIONS_ENDPOINT}/"
        f"{organization_id}/sales/analytics"
    )

    response = client.get(
        analytics_endpoint,
        headers=headers,
        params={
            "start_date": "2026-08-02",
            "end_date": "2026-08-02",
        },
    )

    assert response.status_code == 200

    payload = response.json()

    assert payload["start_date"] == "2026-08-02"
    assert payload["end_date"] == "2026-08-02"

    summary = payload["summary"]

    assert float(summary["total_revenue"]) == 400.0
    assert summary["total_units_sold"] == 2
    assert summary["total_sales_records"] == 1
    assert summary["products_sold"] == 1

    assert len(payload["revenue_trend"]) == 1

    assert (
        payload["revenue_trend"][0]["sale_date"]
        == "2026-08-02"
    )


def test_sales_analytics_returns_empty_state(
    client: TestClient,
    sales_context: dict[str, object],
) -> None:
    """Return zero metrics when an organization has no sales."""

    headers = sales_context["headers"]
    organization_id = int(
        sales_context["organization_id"],
    )

    analytics_endpoint = (
        f"{ORGANIZATIONS_ENDPOINT}/"
        f"{organization_id}/sales/analytics"
    )

    response = client.get(
        analytics_endpoint,
        headers=headers,
    )

    assert response.status_code == 200

    payload = response.json()
    summary = payload["summary"]

    assert float(summary["total_revenue"]) == 0.0
    assert summary["total_units_sold"] == 0
    assert summary["total_sales_records"] == 0
    assert float(
        summary["average_selling_price"],
    ) == 0.0
    assert summary["products_sold"] == 0

    assert payload["revenue_trend"] == []
    assert payload["product_performance"] == []


def test_sales_analytics_rejects_invalid_date_range(
    client: TestClient,
    sales_context: dict[str, object],
) -> None:
    """Reject a start date later than the end date."""

    headers = sales_context["headers"]
    organization_id = int(
        sales_context["organization_id"],
    )

    analytics_endpoint = (
        f"{ORGANIZATIONS_ENDPOINT}/"
        f"{organization_id}/sales/analytics"
    )

    response = client.get(
        analytics_endpoint,
        headers=headers,
        params={
            "start_date": "2026-08-10",
            "end_date": "2026-08-01",
        },
    )

    assert response.status_code == 422

    assert response.json()["detail"] == (
        "start_date cannot be later than end_date."
    )


def test_another_sme_cannot_access_sales_analytics(
    client: TestClient,
    sales_context: dict[str, object],
) -> None:
    """Hide another SME organization's analytics."""

    organization_id = int(
        sales_context["organization_id"],
    )

    other_headers = register_and_login(
        client,
        account_type="sme",
        prefix="sales-analytics-other-sme",
    )

    analytics_endpoint = (
        f"{ORGANIZATIONS_ENDPOINT}/"
        f"{organization_id}/sales/analytics"
    )

    response = client.get(
        analytics_endpoint,
        headers=other_headers,
    )

    assert response.status_code == 404


def upload_sales(
    client: TestClient,
    context: dict[str, object],
    rows: list[str],
    filename: str = "sales.csv",
    line_ending: str = "\n",
):
    """Upload sales rows, filling in this test's SKU."""

    content = line_ending.join(
        ["sku,sale_date,quantity,unit_price,currency"]
        + [row.replace("SKU", str(context["sku"])) for row in rows],
    )

    return client.post(
        str(context["imports_endpoint"]),
        headers=context["headers"],
        files={"file": (filename, content.encode("utf-8"), "text/csv")},
    )


def saved_sales(
    database_session: Session,
    context: dict[str, object],
) -> tuple[int, int]:
    """Return how many sales and units this organization has saved."""

    database_session.rollback()

    return tuple(
        database_session.execute(
            select(
                func.count(SalesRecord.id),
                func.coalesce(func.sum(SalesRecord.quantity), 0),
            )
            .join(SalesImport, SalesImport.id == SalesRecord.sales_import_id)
            .where(SalesImport.organization_id == context["organization_id"]),
        ).one(),
    )


def test_the_same_sales_cannot_be_imported_twice(
    client: TestClient,
    database_session: Session,
    sales_context: dict[str, object],
) -> None:
    """Catch the same file, also when renamed, re-saved or reordered."""

    rows = ["SKU,2026-08-01,2,1000,PKR", "SKU,2026-08-02,3,1000,PKR"]
    first = upload_sales(client, sales_context, rows)
    assert first.status_code == 201
    import_id = first.json()["sales_import"]["id"]

    copies = [
        upload_sales(client, sales_context, rows),
        upload_sales(client, sales_context, rows, "another-name.csv"),
        upload_sales(client, sales_context, rows, line_ending="\r\n"),
        upload_sales(
            client,
            sales_context,
            ["SKU,2026-08-02,3,1000.00,", "SKU,2026-08-01,2,1000,pkr"],
        ),
    ]

    for copy in copies:
        assert copy.status_code == 409
        assert f"#{import_id}" in copy.json()["detail"]
        assert "Nothing was added" in copy.json()["detail"]

    assert saved_sales(database_session, sales_context) == (2, 5)

    history = client.get(
        str(sales_context["imports_endpoint"]),
        headers=sales_context["headers"],
    ).json()
    assert [item["id"] for item in history["items"]] == [import_id]


def test_a_file_with_old_and_new_sales_adds_only_the_new_ones(
    client: TestClient,
    database_session: Session,
    sales_context: dict[str, object],
) -> None:
    """A corrected or longer file must not count its earlier rows again."""

    first = upload_sales(
        client,
        sales_context,
        ["SKU,2026-08-01,2,1000,PKR", "SKU,2026-08-02,wrong,1000,PKR"],
    ).json()
    assert first["sales_import"]["accepted_rows"] == 1

    response = upload_sales(
        client,
        sales_context,
        [
            "SKU,2026-08-01,2,1000,PKR",
            "SKU,2026-08-02,3,1000,PKR",
            "SKU,2026-08-03,1,-5,PKR",
        ],
    )
    result = response.json()

    assert response.status_code == 201
    assert result["duplicate_row_numbers"] == [2]
    assert result["duplicate_import_ids"] == [first["sales_import"]["id"]]
    assert [error["row_number"] for error in result["row_errors"]] == [4]

    sales_import = result["sales_import"]
    assert sales_import["status"] == "completed_with_errors"
    assert sales_import["total_rows"] == 3
    assert sales_import["accepted_rows"] == 1
    assert sales_import["rejected_rows"] == 2
    assert "1 sales row(s) were rejected" in sales_import["error_message"]
    assert "1 sales row(s) were already saved" in sales_import["error_message"]
    assert saved_sales(database_session, sales_context) == (2, 5)


def test_an_import_that_saved_nothing_can_be_retried(
    client: TestClient,
    database_session: Session,
    sales_context: dict[str, object],
) -> None:
    """Adding the missing product and sending the same file must work."""

    rows = ["SKU-NEW,2026-08-01,2,1000,PKR"]
    assert (
        upload_sales(client, sales_context, rows)
        .json()["sales_import"]["accepted_rows"]
        == 0
    )

    created = client.post(
        f"{ORGANIZATIONS_ENDPOINT}/{sales_context['organization_id']}/products",
        headers=sales_context["headers"],
        json={
            "name": "Product added later",
            "sku": f"{sales_context['sku']}-NEW",
            "cost_price": 500,
            "selling_price": 1000,
            "currency": "PKR",
        },
    )
    assert created.status_code == 201

    retry = upload_sales(client, sales_context, rows)
    assert retry.status_code == 201
    assert retry.json()["sales_import"]["accepted_rows"] == 1
    assert saved_sales(database_session, sales_context) == (1, 2)


def test_identical_real_sales_are_kept(
    client: TestClient,
    database_session: Session,
    sales_context: dict[str, object],
) -> None:
    """Two equal sales on one day are two sales, not a duplicate."""

    sale = "SKU,2026-08-01,1,1000,PKR"
    first = upload_sales(client, sales_context, [sale, sale])
    assert first.json()["sales_import"]["accepted_rows"] == 2

    # The same day with a different quantity or price is another sale.
    other = upload_sales(
        client,
        sales_context,
        ["SKU,2026-08-01,2,1000,PKR", "SKU,2026-08-01,1,900,PKR"],
    )
    assert other.json()["sales_import"]["accepted_rows"] == 2

    # A third identical sale is added by listing all three.
    assert upload_sales(client, sales_context, [sale]).status_code == 409
    third = upload_sales(client, sales_context, [sale] * 3).json()
    assert third["sales_import"]["accepted_rows"] == 1
    assert third["duplicate_row_numbers"] == [2, 3]
    assert saved_sales(database_session, sales_context) == (5, 6)


def test_another_organization_can_import_the_same_sales(
    client: TestClient,
    sales_context: dict[str, object],
) -> None:
    """Duplicates are checked inside one organization only."""

    rows = ["SKU,2026-08-01,2,1000,PKR"]
    assert upload_sales(client, sales_context, rows).status_code == 201

    headers = register_and_login(
        client,
        account_type="sme",
        prefix="sales-same-file",
    )
    organization_id = client.post(
        ORGANIZATIONS_ENDPOINT,
        headers=headers,
        json={"name": f"Same file shop {uuid4().hex[:8]}"},
    ).json()["id"]
    client.post(
        f"{ORGANIZATIONS_ENDPOINT}/{organization_id}/products",
        headers=headers,
        json={
            "name": "Same SKU",
            "sku": sales_context["sku"],
            "cost_price": 500,
            "selling_price": 1000,
            "currency": "PKR",
        },
    )

    response = upload_sales(
        client,
        {
            **sales_context,
            "headers": headers,
            "imports_endpoint": (
                f"{ORGANIZATIONS_ENDPOINT}/{organization_id}/sales/imports"
            ),
        },
        rows,
    )
    assert response.status_code == 201
    assert response.json()["sales_import"]["accepted_rows"] == 1


def test_simultaneous_imports_save_the_sales_once(
    client: TestClient,
    database_session: Session,
    sales_context: dict[str, object],
) -> None:
    """A second upload waits for the first one before it checks."""

    owner_id = client.get(
        "/api/v1/auth/me",
        headers=sales_context["headers"],
    ).json()["id"]
    start = Barrier(4)
    service = SalesService()
    check_saved_sales = service._split_saved_sales

    def check_together(*args, **kwargs):
        # Every upload reaches the check before any of them saves.
        start.wait(timeout=10)
        return check_saved_sales(*args, **kwargs)

    service._split_saved_sales = check_together

    create_record = service.repository.create_sales_record

    def create_slowly(*args, **kwargs):
        sleep(0.2)
        return create_record(*args, **kwargs)

    service.repository.create_sales_record = create_slowly

    def run_import(_number: int) -> int:
        # The test database, never the one from the settings.
        with Session(database_session.get_bind()) as session:
            try:
                service.process_csv_import(
                    session,
                    organization_id=int(sales_context["organization_id"]),
                    user_id=owner_id,
                    filename="sales.csv",
                    file_content=(
                        "sku,sale_date,quantity,unit_price\n"
                        f"{sales_context['sku']},2026-08-01,2,1000\n"
                        f"{sales_context['sku']},2026-08-02,3,1000\n"
                    ).encode(),
                )
            except HTTPException as error:
                return error.status_code
        return 201

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = sorted(pool.map(run_import, range(4)))

    assert results == [201, 409, 409, 409]
    assert saved_sales(database_session, sales_context) == (2, 5)


def test_future_sale_dates_are_rejected(
    client: TestClient,
    database_session: Session,
    sales_context: dict[str, object],
) -> None:
    """Today in Pakistan is accepted and tomorrow is not."""

    today = datetime.now(ZoneInfo("Asia/Karachi")).date()
    tomorrow = today + timedelta(days=1)

    result = upload_sales(
        client,
        sales_context,
        [f"SKU,{today},2,1000,PKR", f"SKU,{tomorrow},2,1000,PKR"],
    ).json()

    assert result["sales_import"]["accepted_rows"] == 1
    assert len(result["row_errors"]) == 1
    error = result["row_errors"][0]
    assert error["row_number"] == 3
    assert error["field"] == "sale_date"
    assert "cannot be in the future" in error["message"]
    assert error["value"] == tomorrow.isoformat()
    assert saved_sales(database_session, sales_context) == (1, 2)


def test_inventory_advice_ignores_a_saved_future_sale(
    client: TestClient,
    database_session: Session,
    sales_context: dict[str, object],
) -> None:
    """A future sale saved before the check must not change the advice."""

    today = datetime.now(ZoneInfo("Asia/Karachi")).date()
    uploaded = upload_sales(
        client,
        sales_context,
        [
            f"SKU,{today - timedelta(days=day)},{2 + day % 3},1000,PKR"
            for day in range(30)
        ],
    ).json()
    assert uploaded["sales_import"]["accepted_rows"] == 30

    def advice() -> dict:
        response = client.get(
            f"{ORGANIZATIONS_ENDPOINT}/{sales_context['organization_id']}"
            f"/products/{sales_context['business_product_id']}"
            "/inventory-advice",
            headers=sales_context["headers"],
            params={"lead_time_days": 7},
        )
        assert response.status_code == 200
        return response.json()

    before = advice()
    assert before["reorder_point"] > 0

    database_session.add(
        SalesRecord(
            sales_import_id=uploaded["sales_import"]["id"],
            business_product_id=sales_context["business_product_id"],
            source_row_number=999,
            sale_date=today + timedelta(days=1500),
            quantity=1,
            unit_price=1000,
            total_revenue=1000,
            currency="PKR",
        ),
    )
    database_session.commit()

    assert advice()["reorder_point"] == before["reorder_point"]
