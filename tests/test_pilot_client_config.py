from scripts.create_pilot_client import validate_payload


def valid_payload():
    return {
        "client": {
            "name": "Pilot Organization",
            "email": "pilot@example.com",
            "client_type": "political_party",
            "plan": "pro",
        },
        "user": {
            "name": "Pilot Operator",
            "email": "operator@example.com",
        },
        "watchlist": [{
            "item_type": "entity",
            "label": "Primary party",
            "value": "Пилот Партија",
        }],
    }


def test_valid_pilot_client_config_passes():
    assert validate_payload(valid_payload()) == []


def test_template_placeholders_are_rejected():
    payload = valid_payload()
    payload["client"]["name"] = "REPLACE WITH CLIENT"

    assert "client.name still contains a template placeholder" in validate_payload(
        payload
    )


def test_a_pilot_watchlist_item_can_actually_be_created():
    """`aliases` is a key of the config file, not a column on the model.
    It was passed straight to the constructor, so the one script the
    owner runs to onboard the first paying client raised TypeError on
    its first watchlist item -- and only `validate_payload` was tested."""
    import inspect

    from scripts import create_pilot_client
    from src.models.database import ClientWatchlistItem

    source = inspect.getsource(create_pilot_client.main)

    assert "aliases=item.get" not in source
    assert "aliases" not in {column.key for column in ClientWatchlistItem.__table__.columns}
    assert "watchlist_terms(item[\"value\"]" in source, "folded into the value instead"


def test_aliases_become_alternatives_of_the_value():
    from src.search.watchlist_matching import watchlist_terms

    names = watchlist_terms("Талат Џафери", *["Talat Xhaferi", "Џафери"])

    assert names == ["Талат Џафери", "Talat Xhaferi", "Џафери"]


def test_more_alternatives_than_can_be_matched_are_refused_before_apply():
    from scripts.create_pilot_client import validate_payload
    from src.search.watchlist_matching import MAX_ALTERNATIVES

    payload = {
        "client": {
            "name": "Pilot", "email": "a@b.co",
            "client_type": "political_figure", "plan": "pro",
        },
        "user": {"email": "a@b.co", "name": "Pilot user"},
        "watchlist": [{
            "item_type": "keyword",
            "label": "Too many",
            "value": "Име1",
            "aliases": [f"Име{index}" for index in range(2, MAX_ALTERNATIVES + 5)],
        }],
    }

    errors = validate_payload(payload)

    assert any(str(MAX_ALTERNATIVES + 4) in error for error in errors), errors


def test_a_placeholder_alias_is_caught_like_a_placeholder_value():
    from scripts.create_pilot_client import validate_payload

    payload = {
        "client": {
            "name": "Pilot", "email": "a@b.co",
            "client_type": "political_figure", "plan": "pro",
        },
        "user": {"email": "a@b.co", "name": "Pilot user"},
        "watchlist": [{
            "item_type": "entity",
            "label": "Primary monitored person",
            "value": "Талат Џафери",
            "aliases": ["REPLACE WITH LATIN ALIAS"],
        }],
    }

    assert any("placeholder alias" in error for error in validate_payload(payload))
