import pymupdf

doc = pymupdf.open("algebra_7.pdf")


pages = [27]

for pno in pages:
    page = doc[pno]
    text = page.get_text("text")

    armenian = sum(
        0x0530 <= ord(c) <= 0x058F
        for c in text
    )

    print(
        "page:", pno + 1,
        "characters:", len(text),
        "armenian:", armenian
    )

    print(text)
    print("=" * 60)