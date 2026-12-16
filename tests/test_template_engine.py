import pytest

from bulk_mailer.models import EmailTemplate, PlaceholderConfig, Recipient
from bulk_mailer.template_engine import (
    detect_placeholders,
    html_to_plain_text,
    render_email_for_recipient,
    sanitize_html_for_preview,
)


class TestTemplateEngine:
    def test_replaces_default_name_and_contract_placeholders_in_subject_and_body(self) -> None:
        template = EmailTemplate(
            subject="Thông báo hợp đồng {{so_hop_dong}} - {{ten_nguoi_nhan}}",
            body="Kính gửi {{ten_nguoi_nhan}},\n\nSố hợp đồng của quý khách là {{so_hop_dong}}.",
            is_html=False,
        )
        recipient = Recipient(
            id="r1",
            email="khach1@example.com",
            full_name="Nguyễn Văn An",
            contract_number="HD-2026-001",
        )

        rendered = render_email_for_recipient(template, recipient)

        assert rendered.subject == "Thông báo hợp đồng HD-2026-001 - Nguyễn Văn An"
        assert rendered.body == "Kính gửi Nguyễn Văn An,\n\nSố hợp đồng của quý khách là HD-2026-001."
        assert rendered.is_html is False

    def test_supports_custom_placeholder_tokens_and_fallbacks(self) -> None:
        config = PlaceholderConfig(
            name_token="[TEN_KHACH]",
            contract_token="[MA_HD]",
            default_name="Quý khách",
            default_contract="Đang cập nhật",
            allow_empty_fallback=True,
        )
        template = EmailTemplate(
            subject="Hợp đồng [MA_HD]",
            body="Xin chào [TEN_KHACH], hợp đồng [MA_HD] đã sẵn sàng.",
            is_html=False,
        )
        recipient = Recipient(id="r2", email="khach2@example.com", full_name="", contract_number="")

        rendered = render_email_for_recipient(template, recipient, config)

        assert rendered.subject == "Hợp đồng Đang cập nhật"
        assert rendered.body == "Xin chào Quý khách, hợp đồng Đang cập nhật đã sẵn sàng."

    def test_raises_when_missing_required_value_and_fallback_disabled(self) -> None:
        config = PlaceholderConfig(allow_empty_fallback=False)
        template = EmailTemplate(
            subject="HĐ {{so_hop_dong}}",
            body="Chào {{ten_nguoi_nhan}}",
            is_html=False,
        )
        recipient = Recipient(
            id="r3",
            email="khach3@example.com",
            full_name="Trần Thị B",
            contract_number="",
        )

        with pytest.raises(ValueError, match="số hợp đồng"):
            render_email_for_recipient(template, recipient, config)

    def test_escapes_html_values_when_rendering_html_template(self) -> None:
        template = EmailTemplate(
            subject="Hợp đồng {{so_hop_dong}}",
            body="<p>Xin chào <b>{{ten_nguoi_nhan}}</b> - HĐ: {{so_hop_dong}}</p>",
            is_html=True,
        )
        recipient = Recipient(
            id="r4",
            email="khach4@example.com",
            full_name="Công ty A & <B>",
            contract_number="HD<01>",
        )

        rendered = render_email_for_recipient(template, recipient)

        assert rendered.subject == "Hợp đồng HD<01>"
        assert "Công ty A &amp; &lt;B&gt;" in rendered.body
        assert "HD&lt;01&gt;" in rendered.body
        assert "<script>" not in rendered.body

    def test_replaces_extra_custom_fields_from_recipient(self) -> None:
        template = EmailTemplate(
            subject="Nhắc thanh toán {{so_hop_dong}}",
            body="Chào {{ten_nguoi_nhan}}, hạn thanh toán là {{han_thanh_toan}}.",
            is_html=False,
        )
        recipient = Recipient(
            id="r5",
            email="khach5@example.com",
            full_name="Lê Văn C",
            contract_number="HD-99",
            extra_fields=(("han_thanh_toan", "31/12/2026"),),
        )

        rendered = render_email_for_recipient(template, recipient)

        assert "31/12/2026" in rendered.body

    def test_detect_placeholders_finds_used_tokens(self) -> None:
        template = EmailTemplate(
            subject="HĐ {{so_hop_dong}}",
            body="Chào {{ten_nguoi_nhan}}, mã {{so_hop_dong}}",
            is_html=False,
        )
        tokens = detect_placeholders(template, PlaceholderConfig())
        assert tokens == ("{{ten_nguoi_nhan}}", "{{so_hop_dong}}")

    def test_html_to_plain_text_strips_tags_cleanly(self) -> None:
        html = "<style>body{color:red}</style><script>alert(1)</script><h1>Thông báo</h1><p>Xin chào <b>Nguyễn A</b><br>Số HĐ: HD01</p>"
        plain = html_to_plain_text(html)
        assert "Thông báo" in plain
        assert "Nguyễn A" in plain
        assert "HD01" in plain
        assert "color:red" not in plain
        assert "alert(1)" not in plain
        assert "<b>" not in plain

    def test_single_pass_prevents_cross_field_double_substitution(self) -> None:
        template = EmailTemplate(
            subject="HĐ {{so_hop_dong}}",
            body="Tên: {{ten_nguoi_nhan}} | HĐ: {{so_hop_dong}} | Extra: {{ ghi_chu }}",
            is_html=False,
        )
        recipient = Recipient(
            id="r6",
            email="k6@example.com",
            full_name="{{so_hop_dong}}",
            contract_number="HD-777",
            extra_fields=(("ghi_chu", "Đã xác nhận"),),
        )

        rendered = render_email_for_recipient(template, recipient)
        assert rendered.body == "Tên: {{so_hop_dong}} | HĐ: HD-777 | Extra: Đã xác nhận"

    def test_sanitize_html_for_preview_strips_scripts_events_and_adds_csp(self) -> None:
        raw_html = (
            '<p onclick="alert(1)">Hello</p>'
            '<script>evil()</script>'
            '<a href="javascript:alert(2)">Click</a>'
        )
        safe = sanitize_html_for_preview(raw_html)
        assert "<script" not in safe.lower()
        assert "onclick" not in safe.lower()
        assert "javascript:" not in safe.lower()
        assert "Content-Security-Policy" in safe
        assert "Hello" in safe

    def test_renders_welcome_vina_bracket_placeholders_from_excel_columns(self) -> None:
        from bulk_mailer.models import WELCOME_VINA_BODY, WELCOME_VINA_SUBJECT

        template = EmailTemplate(subject=WELCOME_VINA_SUBJECT, body=WELCOME_VINA_BODY, is_html=False)
        recipient = Recipient(
            id="wv1",
            email="dchi87877@gmail.com",
            full_name="Dương Thị Yến",
            contract_number="024194010339",
            columns=(
                ("Họ và tên", "Dương Thị Yến"),
                ("Số CMND/CCCD", "024194010339"),
                ("Ngày tháng năm sinh", "21/06/1994"),
                ("Tên công ty", "Công ty TNHH Heng Li New Materials Việt Nam"),
                ("Email cty", "dchi87877@gmail.com"),
            ),
        )

        rendered = render_email_for_recipient(template, recipient)

        assert rendered.subject == "Đề nghị hỗ trợ phối hợp xác minh nhân sự - Dương Thị Yến (024194010339)"
        assert "Kính gửi: Công ty TNHH Heng Li New Materials Việt Nam" in rendered.body
        assert "ÔNG/BÀ Dương Thị Yến" in rendered.body
        assert "Số CMND/CCCD: 024194010339" in rendered.body
        assert "sinh ngày: 21/06/1994" in rendered.body
        assert "[Họ và tên]" not in rendered.body
        assert "[Tên công ty]" not in rendered.body
        assert "[Số CMND/CCCD]" not in rendered.body
        assert "[Ngày tháng năm sinh]" not in rendered.body
