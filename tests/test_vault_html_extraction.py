from cyrenza.vault.native_structure import _html_visible_text


def test_html_visible_text_removes_markup_and_preserves_table_rows() -> None:
    source = """
    <html><head><style>.hidden { display:none }</style><script>bad()</script></head>
    <body>
      <table>
        <tr><td><b>Tenant:</b></td><td>Nuance Communications, Inc.</td></tr>
        <tr><td>Base Rent:</td><td>$32,328.00 per month</td></tr>
      </table>
      <p>Expiration Date: August 14, 2009</p>
    </body></html>
    """
    text = _html_visible_text(source)
    assert [line for line in text.splitlines() if line] == [
        "Tenant: Nuance Communications, Inc.",
        "Base Rent: $32,328.00 per month",
        "Expiration Date: August 14, 2009",
    ]
    assert "<td>" not in text
    assert "bad()" not in text
