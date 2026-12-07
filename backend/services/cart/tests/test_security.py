from cart.core.security import new_guest_token, request_hash, token_hash


def test_guest_tokens_are_random_and_only_hashes_need_persisting():
    first, second = new_guest_token(), new_guest_token()
    assert first != second and len(first) >= 32
    assert token_hash(first) != first and len(token_hash(first)) == 64


def test_request_hash_is_deterministic_and_order_independent():
    assert request_hash({"a": 1, "b": 2}) == request_hash({"b": 2, "a": 1})
