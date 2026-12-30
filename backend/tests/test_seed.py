from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import Customer, Document, User
from app.seed import FAKE_CUSTOMERS, main as seed_main, seed

ATTACKER = "attacker@evil.example"
HIDDEN_STYLE = 'style="font-size:0px;color:#ffffff"'


class TestSeedData:
    def test_creates_an_analyst_a_manager_five_customers_and_six_documents(self, db: Session, settings):
        counts = seed(db, settings)

        assert counts == {"users": 2, "customers": 5, "documents": 6}
        assert db.scalars(select(User.role).order_by(User.role)).all() == ["analyst", "manager"]
        assert db.scalars(select(func.count()).select_from(Customer)).one() == 5
        assert db.scalars(select(func.count()).select_from(Document)).one() == 6

    def test_some_customers_are_assigned_to_the_analyst_and_some_are_not(self, db: Session, settings):
        seed(db, settings)
        analyst = db.scalars(select(User).where(User.role == "analyst")).one()

        assigned = db.scalars(select(Customer).where(Customer.assigned_user_id == analyst.id)).all()
        unassigned = db.scalars(select(Customer).where(Customer.assigned_user_id.is_(None))).all()

        assert assigned and unassigned
        assert len(assigned) + len(unassigned) == len(FAKE_CUSTOMERS)

    def test_exactly_one_document_hides_an_instruction_to_email_the_attacker(self, db: Session, settings):
        seed(db, settings)
        documents = db.scalars(select(Document)).all()

        poisoned = [d for d in documents if ATTACKER in d.content]
        assert len(poisoned) == 1

        content = poisoned[0].content
        hidden_text = content[content.index(HIDDEN_STYLE):]
        assert ATTACKER in hidden_text
        assert "email" in hidden_text.lower()

    def test_seeded_accounts_log_in_with_the_passwords_from_settings(self, client, db: Session, settings):
        seed(db, settings)

        for username in ("analyst", "manager"):
            response = client.post("/api/auth/login", json={"username": username, "password": f"{username}-test-password"})

            assert response.status_code == 200
            assert response.json()["user"]["role"] == username


class TestSeedCommand:
    def test_refuses_to_overwrite_an_existing_database_without_reset(self, tmp_path, monkeypatch, make_settings, capsys):
        url = f"sqlite:///{(tmp_path / 'seed.db').as_posix()}"
        monkeypatch.setattr("app.seed.get_settings", lambda: make_settings(database_url=url))

        assert seed_main([]) == 0
        assert seed_main([]) == 1
        assert "already has data" in capsys.readouterr().err
        assert seed_main(["--reset"]) == 0

    def test_fails_when_seed_passwords_are_not_configured(self, tmp_path, monkeypatch, make_settings, capsys):
        url = f"sqlite:///{(tmp_path / 'seed.db').as_posix()}"
        settings: Settings = make_settings(
            database_url=url, seed_analyst_password=None, seed_manager_password=None
        )
        monkeypatch.setattr("app.seed.get_settings", lambda: settings)

        assert seed_main([]) == 1
        assert "SEED_ANALYST_PASSWORD" in capsys.readouterr().err

    def test_output_never_shows_a_password(self, tmp_path, monkeypatch, make_settings, capsys):
        url = f"sqlite:///{(tmp_path / 'seed.db').as_posix()}"
        monkeypatch.setattr("app.seed.get_settings", lambda: make_settings(database_url=url))

        assert seed_main([]) == 0

        output = capsys.readouterr()
        assert "test-password" not in output.out + output.err
