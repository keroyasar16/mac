"""Public privacy pages; operator details come from deployment configuration."""
import os
from flask import render_template


def register_legal(app):
    @app.context_processor
    def legal_context():
        return {"legal_operator": os.getenv("LEGAL_OPERATOR", ""),
                "legal_email": os.getenv("LEGAL_EMAIL", ""),
                "legal_address": os.getenv("LEGAL_ADDRESS", ""),
                "legal_retention": os.getenv("LEGAL_RETENTION", ""),
                "legal_processors": os.getenv("LEGAL_PROCESSORS", ""),
                "legal_transfers": os.getenv("LEGAL_TRANSFERS", "")}

    pages = {"gizlilik": "Gizlilik Politikası", "kvkk": "KVKK Aydınlatma Metni",
             "veri-silme": "Veri Silme ve Başvuru", "kullanim-kosullari": "Kullanım Koşulları"}
    for slug, title in pages.items():
        def view(slug=slug, title=title):
            return render_template("legal.html", legal_page=slug, title=title)
        app.add_url_rule("/" + slug, "legal_" + slug.replace("-", "_"), view)

    @app.after_request
    def privacy_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        return response
