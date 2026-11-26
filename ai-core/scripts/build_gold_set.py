"""Write and sanity-check the gold eval set (data/eval/gold.jsonl).

Each row: id, type, lang, question, doc_ids, evidence (exact phrases from the
corpus), answer. Types:
  vi / en         : question and document in the same language
  cross_lingual   : question in one language, answer in a document in the other
  no_diacritics   : Vietnamese typed without tone marks (common on phones)
  no_answer       : plausible question the corpus cannot answer (doc_ids = [])

Checks: every evidence phrase occurs in its document; no_answer rows
have no gold docs. Run: python scripts/build_gold_set.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from startuplens_rag.ingest import load_corpus  # noqa: E402
from startuplens_rag.metrics import _match_form  # noqa: E402

KL, NH, CN, VD, TT = "vi:Kỳ lân (tài chính)", "vi:Ngân hàng Nhà nước Việt Nam", \
    "vi:Công nghệ tài chính", "vi:Ví điện tử", "vi:Thanh toán di động"
GV, SA, KN, TS = "vi:Gọi vốn cộng đồng", "vi:Phần mềm dạng dịch vụ", "vi:Khởi nghiệp", \
    "vi:Tiền kỹ thuật số"
CAC, CH, PMF, SER = "en:Customer acquisition cost", "en:Churn rate", "en:Product–market fit", \
    "en:Series A round"
SW, MO, NE, FT = "en:Switching barriers", "en:Economic moat", "en:Network effect", \
    "en:Financial technology"
SAAS, DD, VC = "en:Software as a service", "en:Due diligence", "en:Venture capital"

ROWS = [
    # --- Vietnamese ---
    # q01/q02: the "Khởi nghiệp" article also answers these; it was missing from
    # the v1 labels and found during failure analysis (see README).
    ("vi", "Thuật ngữ 'kỳ lân' cho công ty khởi nghiệp do ai đặt ra?", [KL, KN],
     ["bởi nhà đầu tư mạo hiểm Aileen Lee", "nhà đầu tư mạo hiểm Aileen Lee đặt ra"], "Nhà đầu tư mạo hiểm Aileen Lee, năm 2013."),
    ("vi", "Công ty khởi nghiệp trị giá trên 10 tỉ USD được gọi là gì?", [KL, KN],
     ["Decacorn là từ được sử dụng cho các công ty trên 10 tỉ USD",
      "công ty được gọi là decacorn"], "Decacorn."),
    ("vi", "Ngân hàng Quốc gia Việt Nam được thành lập theo sắc lệnh nào?", [NH],
     ["sắc lệnh số 15/SL"], "Sắc lệnh số 15/SL ngày 6/5/1951."),
    ("vi", "Năm 1960 Ngân hàng Quốc gia Việt Nam được đổi tên thành gì?", [NH],
     ["đổi tên ngân hàng này thành Ngân hàng Nhà nước Việt Nam"], "Ngân hàng Nhà nước Việt Nam."),
    ("vi", "Đầu tư toàn cầu vào công nghệ tài chính tăng bao nhiêu từ 2008 đến 2015?", [CN],
     ["tăng hơn 2,200% từ 930 triệu USD năm 2008"], "Hơn 2.200%, từ 930 triệu lên hơn 22 tỷ USD."),
    ("vi", "Ở Nhật Bản ví điện tử trên điện thoại được gọi là gì?", [VD],
     ["Osaifu-keitai"], "Osaifu-keitai (ví di động)."),
    ("vi", "ECML là gì?", [VD],
     ["Ngôn ngữ mẫu trong thương mại điện tử (ECML) là một giao thức"],
     "Giao thức quy định cách bán lẻ tạo hóa đơn thanh toán."),
    ("vi", "Bao nhiêu phần trăm người mua hàng online hủy đơn vì phải điền hóa đơn thanh toán?",
     [VD], ["Có hơn 25% những người mua hàng trên mạng"], "Hơn 25%."),
    ("vi", "Hai loại gọi vốn cộng đồng chính là gì?", [GV],
     ["Thưởng huy động vốn từ cộng đồng", "Gây quỹ cộng đồng bằng cổ phiếu"],
     "Dựa trên phần thưởng và bằng cổ phiếu (vốn chủ sở hữu)."),
    ("vi", "Năm 2015 thế giới huy động được bao nhiêu tiền bằng gọi vốn cộng đồng?", [GV],
     ["34 tỷ đô la Mỹ"], "34 tỷ USD."),
    ("vi", "Theo Gartner, doanh số SaaS năm 2018 dự kiến đạt bao nhiêu?", [SA],
     ["tăng 23% lên 72 tỷ USD"], "72 tỷ USD (tăng 23%)."),
    ("vi", "Theo ông Trương Gia Bình, bán cà phê, bán phở có phải là khởi nghiệp không?", [KN],
     ["bán cà phê, bán phở thì không thể gọi là khởi nghiệp"], "Không."),
    ("vi", "Ngân hàng Trung ương châu Âu mô tả tiền điện tử như thế nào?", [TS],
     ["tiền điện tử là giá trị tiền tệ được lưu trữ trên một thiết bị điện tử"],
     "Giá trị tiền tệ lưu trên thiết bị điện tử, dùng thanh toán cho bên khác bên phát hành."),
    # --- Vietnamese without diacritics ---
    ("no_diacritics", "ngan hang nha nuoc viet nam dai dien tai nhung to chuc quoc te nao", [NH],
     ["Quỹ Tiền tệ Quốc tế (IMF), Nhóm Ngân hàng Thế giới (WB)"], "IMF, WB, ADB, IIB, IBEC, AIIB."),
    ("no_diacritics", "bao nhieu phan tram nguoi truong thanh tren the gioi khong co tai khoan ngan hang",
     [TT], ["ước tính chiếm tới 50% dân số trưởng thành"], "Khoảng 50%."),
    # --- English ---
    ("en", "How is customer acquisition cost calculated with the simple method?", [CAC],
     ["divides the total marketing costs to acquire new customers by the total number of customers acquired"],
     "Total marketing cost for new customers divided by customers acquired in the period."),
    ("en", "What LTV to CAC ratio is considered a very good level?", [CAC],
     ["3:1 - A very good level"], "3:1."),
    ("en", "A company lost 50 of its 500 customers in a month. What is the churn rate?", [CH],
     ["the total churn rate is 10%"], "10%."),
    ("en", "What average customer lifetime does a 25 percent annual churn rate imply?", [CH],
     ["an annual churn rate of 25 percent implies an average customer life of four years"],
     "Four years."),
    ("en", "What is rotational churn?", [CH],
     ["the phenomenon where a customer churns and immediately rejoins"],
     "A customer churns and immediately rejoins, e.g. for new-customer offers."),
    ("en", "What is the 40% rule for product-market fit?", [PMF],
     ["at least 40% percent of surveyed customers indicate"],
     "At least 40% of surveyed customers would be 'very disappointed' without the product."),
    ("en", "Who popularized the term product-market fit?", [PMF],
     ["Marc Andreessen of Andreessen Horowitz later popularized the term"], "Marc Andreessen."),
    ("en", "What share of a company do Series A investors typically buy?", [SER],
     ["Series A investors typically purchase 10% to 30% of the company"], "10% to 30%."),
    ("en", "How long is Series A capital usually meant to last?", [SER],
     ["capitalize the company for 6 months to 2 years"], "6 months to 2 years."),
    ("en", "What are the three main categories of switching barriers?", [SW],
     ["procedural switching barriers, financial switching barriers, and relational switching barriers"],
     "Procedural, financial and relational."),
    ("en", "Give examples of economic moats.", [MO],
     ["network effect, intangible assets, cost advantage, switching costs, and efficient scale"],
     "Network effect, intangible assets, cost advantage, switching costs, efficient scale."),
    ("en", "What is a direct network effect?", [NE],
     ["Direct network effects arise when a given user's utility increases"],
     "A user's utility rises with the number of other users of the same product."),
    ("en", "When was the term fintech first documented?", [FT],
     ["The earliest documented use of the term dates back to 1967"], "1967, in The Boston Globe."),
    ("en", "What revenue models are common for SaaS products?", [SAAS],
     ["Common SaaS revenue models include freemium, subscription, and usage-based fees"],
     "Freemium, subscription, usage-based fees."),
    ("en", "Which law made due diligence a specialized legal term?", [DD],
     ["Securities Act of 1933"], "The US Securities Act of 1933."),
    ("en", "What exit events do venture capitalists hope for?", [VC],
     ["such as the company selling shares to the public for the first time"],
     "An IPO, a merger, or a sale to another company or financial buyer."),
    # --- Cross-lingual ---
    ("cross_lingual", "Phương pháp phức tạp tính chi phí thu hút khách hàng (CAC) gồm những khoản nào?",
     [CAC], ["the complex method includes sales and marketing wages"],
     "Chi phí marketing, lương sales/marketing, phần mềm, dịch vụ chuyên môn, chi phí chung."),
    ("cross_lingual", "Gross churn và net churn khác nhau ở điểm nào?", [CH],
     ["The difference between the two measures is the number of new subscribers"],
     "Chênh lệch là số thuê bao mới gia nhập trong cùng kỳ."),
    ("cross_lingual", "Nhà đầu tư vòng Series A thường mua bao nhiêu phần trăm công ty?", [SER],
     ["Series A investors typically purchase 10% to 30% of the company"], "10% đến 30%."),
    ("cross_lingual", "Hiệu ứng mạng lưới là gì?", [NE],
     ["the value or utility a user derives from a good or service depends on the number of users"],
     "Giá trị người dùng nhận được phụ thuộc vào số người dùng sản phẩm tương thích."),
    ("cross_lingual", "Andy Rachleff nêu những sai lầm phổ biến nào khi tìm product-market fit?", [PMF],
     ["there are four common product–market fit mistakes"],
     "Ưu tiên khách nổi tiếng, đổi sản phẩm thay vì đổi khách hàng, tăng trưởng trước giá trị, "
     "chậm đổi mới."),
    ("cross_lingual", "Rào cản chuyển đổi về tài chính gồm những gì?", [SW],
     ["Sunk costs are the considerations of costs"], "Chi phí chìm và chi phí mất hiệu năng/lợi ích."),
    ("cross_lingual", "Who is the governor of the State Bank of Vietnam?", [NH],
     ["Thống đốc: Phạm Đức Ấn"], "Phạm Đức Ấn."),
    ("cross_lingual", "What was ByteDance's valuation in March 2025?", [KL],
     ["315 tỉ USD (tháng 3 năm 2025)"], "315 billion USD."),
    # --- No answer in corpus (several are near misses on purpose) ---
    ("no_answer", "MoMo có bao nhiêu người dùng tại Việt Nam?", [], [], None),
    ("no_answer", "Lãi suất tái cấp vốn hiện nay của Ngân hàng Nhà nước là bao nhiêu?", [], [], None),
    ("no_answer", "Việt Nam quy định cơ chế sandbox cho fintech như thế nào?", [], [], None),
    ("no_answer", "Hạn mức giao dịch ví điện tử mỗi tháng theo quy định là bao nhiêu?", [], [], None),
    ("no_answer", "What was Stripe's valuation in its latest funding round?", [], [], None),
    ("no_answer", "What is the average CAC of Vietnamese e-wallets?", [], [], None),
    ("no_answer", "How much did Vietnamese fintech startups raise in 2024?", [], [], None),
    ("no_answer", "What is the typical Series B round size in Southeast Asia?", [], [], None),
]


def main() -> int:
    docs = {d.id: d for d in load_corpus(ROOT / "data" / "corpus")}
    out, errors = [], []
    for n, (qtype, question, doc_ids, evidence, answer) in enumerate(ROWS, start=1):
        for doc_id in doc_ids:
            if doc_id not in docs:
                errors.append(f"q{n}: unknown doc {doc_id}")
        for phrase in evidence:
            if not any(_match_form(phrase) in _match_form(docs[d].text) for d in doc_ids):
                errors.append(f"q{n}: evidence not found: {phrase!r}")
        if qtype == "no_answer" and (doc_ids or evidence):
            errors.append(f"q{n}: no_answer rows must not have gold docs")
        lang = "vi" if qtype in {"vi", "no_diacritics"} else "en" if qtype == "en" else (
            "mixed" if qtype == "cross_lingual" else "vi" if any(c in question for c in "ăâđêôơư")
            else "en")
        out.append({"id": f"q{n:02d}", "type": qtype, "lang": lang, "question": question,
                    "doc_ids": doc_ids, "evidence": evidence, "answer": answer})
    if errors:
        print("\n".join(errors))
        return 1
    path = ROOT / "data" / "eval" / "gold.jsonl"
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out), "utf-8")
    counts: dict[str, int] = {}
    for r in out:
        counts[r["type"]] = counts.get(r["type"], 0) + 1
    print(f"wrote {len(out)} rows to {path.relative_to(ROOT)}: {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
