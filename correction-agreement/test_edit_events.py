"""표층형 재조합 규칙의 회귀 검사."""
import unittest
from unittest.mock import patch

import edit_events as ee
from edit_events import (
    is_alternate_honorific_repair,
    join_morphemes,
    repair_duplicated_replacement_ending,
    repair_omitted_deletion_morphemes,
)


class JoinMorphemesTest(unittest.TestCase):
    def test_etm_nominal_boundary_is_spaced(self):
        parts = [("다가오", "VV"), ("는", "ETM"), ("차", "NNG"), ("를", "JKO")]
        self.assertEqual(join_morphemes(parts), "다가오는 차를")

    def test_rieul_etm_is_realized_once(self):
        self.assertEqual(join_morphemes([("놀", "VV"), ("ㄹ", "ETM")]), "놀")
        self.assertEqual(join_morphemes([("만들", "VV"), ("ㄹ", "ETM")]), "만들")
        self.assertEqual(
            join_morphemes([("들", "VV"), ("ㄹ", "ETM"), ("것", "NNB")]),
            "들 것",
        )

    def test_eul_etm_is_inserted_after_consonant_stem(self):
        self.assertEqual(join_morphemes([("좋", "VA"), ("ㄹ", "ETM")]), "좋을")
        self.assertEqual(join_morphemes([("먹", "VV"), ("ㄹ", "ETM")]), "먹을")
        self.assertEqual(join_morphemes([("춥", "VA"), ("ㄹ", "ETM")]), "추울")
        self.assertEqual(
            join_morphemes([("어렵", "VA"), ("ㄹ", "ETM"), ("것", "NNB")]),
            "어려울 것",
        )

    def test_digeut_irregular_is_whitelisted(self):
        self.assertEqual(join_morphemes([("듣", "VV"), ("으니", "EC")]), "들으니")
        self.assertEqual(join_morphemes([("듣", "VV"), ("어", "EC")]), "들어")
        self.assertEqual(join_morphemes([("받", "VV"), ("으니", "EC")]), "받으니")

    def test_copula_contraction_after_vowel(self):
        self.assertEqual(join_morphemes([("거", "NNB"), ("이", "VCP"), ("에요", "EF")]), "거예요")
        self.assertEqual(join_morphemes([("의사", "NNG"), ("이", "VCP"), ("어요", "EF")]), "의사예요")
        self.assertEqual(join_morphemes([("책", "NNG"), ("이", "VCP"), ("에요", "EF")]), "책이에요")
        self.assertEqual(join_morphemes([("언제", "NP"), ("이", "VCP"), ("든지", "EC")]), "언제든지")
        self.assertEqual(join_morphemes([("사람", "NNG"), ("이", "VCP"), ("든지", "EC")]), "사람이든지")

    def test_existing_contractions_still_work(self):
        self.assertEqual(join_morphemes([("가", "VV"), ("았", "EP"), ("어요", "EF")]), "갔어요")
        self.assertEqual(join_morphemes([("입", "VV"), ("어서", "EC")]), "입어서")


class RepairOmittedDeletionMorphemesTest(unittest.TestCase):
    def test_removes_redundant_aeo_before_ending(self):
        parts = [("하", "VV"), ("아", "0"), ("러", "EC")]
        repaired = repair_omitted_deletion_morphemes(parts)
        self.assertEqual(repaired, [("하", "VV"), ("러", "EC")])
        self.assertEqual(join_morphemes(repaired), "하러")
        self.assertEqual(
            join_morphemes(repair_omitted_deletion_morphemes(
                [("보", "VV"), ("아", "0"), ("시", "EP"), ("ㅂ니다", "EF")])),
            "보십니다",
        )

    def test_removes_etm_before_pre_final_ending(self):
        parts = [("보", "VV"), ("ㄹ", "ETM"), ("겠", "EP"), ("습니다", "EF")]
        repaired = repair_omitted_deletion_morphemes(parts)
        self.assertEqual(join_morphemes(repaired), "보겠습니다")

    def test_removes_redundant_form_after_pre_final_ending(self):
        parts = [("약속", "NNG"), ("하", "XSV"), ("았", "EP"), ("은", "0"), ("다", "EF")]
        repaired = repair_omitted_deletion_morphemes(parts)
        self.assertEqual(join_morphemes(repaired), "약속했다")

    def test_removes_duplicated_final_and_trailing_eu(self):
        self.assertEqual(
            join_morphemes(repair_omitted_deletion_morphemes(
                [("크", "VA"), ("ㅂ니다", "EF"), ("다", "0"), (".", "SF")])),
            "큽니다.",
        )
        self.assertEqual(
            join_morphemes(repair_omitted_deletion_morphemes(
                [("가", "VV"), ("ㄹ", "ETM"), ("으", "0")])),
            "갈",
        )

    def test_leaves_valid_split_ending_unchanged(self):
        parts = [("하", "VV"), ("아", "EC"), ("서", "EC")]
        self.assertEqual(repair_omitted_deletion_morphemes(parts), parts)

    def test_removes_original_ending_left_after_compound_replacement(self):
        parts = [("되", "VV"), ("ㄴ다면", "EC"), ("다면", "EC")]
        repaired = repair_duplicated_replacement_ending(parts)
        self.assertEqual(repaired, [("되", "VV"), ("ㄴ다면", "EC")])
        self.assertEqual(join_morphemes(repaired), "된다면")


class AlternateHonorificRepairTest(unittest.TestCase):
    def test_pairs_pronoun_and_sentence_ending_repairs(self):
        ref = {"원어절": "제가", "교정어절": "나는", "오류층위들": "SH"}
        bot = {"고칠곳": "지킬 것이다", "이렇게써요": "지키겠습니다"}
        self.assertTrue(is_alternate_honorific_repair(ref, bot))

    def test_accepts_haeyo_style(self):
        ref = {"원어절": "저는", "교정어절": "나는", "오류층위들": "SH"}
        bot = {"고칠곳": "놀랐다.", "이렇게써요": "놀랐어요."}
        self.assertTrue(is_alternate_honorific_repair(ref, bot))

    def test_does_not_pair_non_sh_or_plain_rewrite(self):
        bot = {"고칠곳": "좋아 안 했다", "이렇게써요": "안 좋아했다"}
        self.assertFalse(is_alternate_honorific_repair(
            {"원어절": "제가", "교정어절": "나는", "오류층위들": "SH"}, bot,
        ))
        self.assertFalse(is_alternate_honorific_repair(
            {"원어절": "제가", "교정어절": "나는", "오류층위들": ""},
            {"고칠곳": "했다", "이렇게써요": "했어요"},
        ))

    def test_builds_one_partial_case_without_duplicate_overcorrection(self):
        ref = {
            "어절_번호": 3, "원어절": "제가", "교정어절": "나는",
            "교정어절_원주석": "나는", "오류양상들": "REP", "오류층위들": "SH",
            "어간없음": False,
        }
        bot = [{"번호": 1, "고칠곳": "지킬 것이다", "이렇게써요": "지키겠습니다"}]
        with (
            patch.object(ee, "build_reference_edits", return_value=(ref,)),
            patch.object(ee, "extract_chatbot_edits", return_value=bot),
            patch.object(ee, "unlabeled_corrections", return_value=frozenset()),
        ):
            cases = ee.build_edit_cases(687, "그래서 앞으로 제가 학교 규칙을 꼭 잘 지킬 것이다.", "x")
        self.assertEqual(len(cases), 1)
        self.assertEqual(cases[0]["auto_candidate"], ee.CAND_PARTIAL)
        self.assertTrue(cases[0]["auto_reason"].startswith("대체 위치 수정:"))
        self.assertEqual(cases[0]["챗봇_고칠곳"], "지킬 것이다")


class AlternateTargetLocationTest(unittest.TestCase):
    def test_pairs_unique_same_target_without_duplicate_overcorrection(self):
        refs = (
            {
                "어절_번호": 2, "원어절": "수영장", "교정어절": "수영장이",
                "교정어절_원주석": "수영장이", "오류양상들": "OM", "오류층위들": "",
                "어간없음": False,
            },
            {
                "어절_번호": 4, "원어절": "인는지", "교정어절": "있는지",
                "교정어절_원주석": "있는지", "오류양상들": "MIF", "오류층위들": "",
                "어간없음": False,
            },
        )
        bot = [
            {"번호": 1, "고칠곳": "어디 인는지", "이렇게써요": "어디 있는지"},
            {"번호": 2, "고칠곳": "문제는", "이렇게써요": "수영장이"},
        ]
        with (
            patch.object(ee, "build_reference_edits", return_value=refs),
            patch.object(ee, "extract_chatbot_edits", return_value=bot),
            patch.object(ee, "unlabeled_corrections", return_value=frozenset()),
        ):
            cases = ee.build_edit_cases(
                1519, "문제는 수영장 어디 인는지 잘 모르겠습니다.", "x")
        self.assertEqual(len(cases), 2)
        subject_case = next(c for c in cases if c["어절_번호"] == 2)
        self.assertEqual(subject_case["auto_candidate"], ee.CAND_PARTIAL)
        self.assertEqual(subject_case["챗봇_고칠곳"], "문제는")
        self.assertEqual(subject_case["챗봇_이렇게써요"], "수영장이")
        self.assertEqual(subject_case["auto_reason"], ee.ALT_TARGET_REASON)


class MultiEditLinkOverrideTest(unittest.TestCase):
    def test_pairs_two_coordinated_edits_as_one_partial_case(self):
        ref = {
            "어절_번호": 3, "원어절": "생활이", "교정어절": "일이",
            "교정어절_원주석": "일이", "오류양상들": "REP", "오류층위들": "",
            "어간없음": False,
        }
        bot = [
            {"번호": 1, "고칠곳": "한국에", "이렇게써요": "한국 생활은"},
            {"번호": 2, "고칠곳": "생활이 있어요", "이렇게써요": "재미있어요"},
        ]
        with (
            patch.object(ee, "build_reference_edits", return_value=(ref,)),
            patch.object(ee, "extract_chatbot_edits", return_value=bot),
            patch.object(ee, "unlabeled_corrections", return_value=frozenset()),
        ):
            cases = ee.build_edit_cases(2223, "한국에 재미있는 생활이 있어요.", "x")
        self.assertEqual(len(cases), 1)
        self.assertEqual(cases[0]["auto_candidate"], ee.CAND_PARTIAL)
        self.assertEqual(cases[0]["챗봇_고칠곳"], "한국에 / 생활이 있어요")
        self.assertEqual(cases[0]["챗봇_이렇게써요"], "한국 생활은 / 재미있어요")
        self.assertEqual(cases[0]["auto_reason"], ee.MULTI_EDIT_REASON)


class RepeatedWordPositionTest(unittest.TestCase):
    def test_suffix_phrase_span_matches_reference_word(self):
        sentence = "봄, 여름, 가을, 겨울을 있어요."
        self.assertEqual(
            ee.position_score_at_word("을 있어요", "겨울을", sentence, 4), 1.0)

        ref = {
            "어절_번호": 4, "원어절": "겨울을", "교정어절": "겨울이",
            "교정어절_원주석": "겨울이", "오류양상들": "REP", "오류층위들": "",
            "어간없음": False,
        }
        bot = [{"번호": 1, "고칠곳": "을 있어요", "이렇게써요": "이 있어요"}]
        with (
            patch.object(ee, "build_reference_edits", return_value=(ref,)),
            patch.object(ee, "extract_chatbot_edits", return_value=bot),
            patch.object(ee, "unlabeled_corrections", return_value=frozenset()),
        ):
            cases = ee.build_edit_cases(13488, sentence, "x")
        self.assertEqual(len(cases), 1)
        self.assertEqual(cases[0]["auto_candidate"], ee.CAND_EXACT)
        self.assertEqual(cases[0]["챗봇_고칠곳"], "을 있어요")

    def test_unique_phrase_span_blocks_fuzzy_match_at_another_position(self):
        sentence = "제가 한국에서 간 장소는 제 한국의 친구 집입니다."
        # '한국에서 간'과 '한국의'는 글자가 비슷해도 서로 다른 위치다.
        self.assertGreater(ee.position_score("한국에서 간", "한국의"), 0.0)
        self.assertEqual(
            ee.position_score_at_word("한국에서 간", "한국의", sentence, 6), 0.0)

    def test_unique_phrase_span_matches_only_the_second_repeated_word(self):
        sentence = "동방신기나 슈퍼주니어나 EXO 등 물건이나 카페 등 많이 있습니다."
        self.assertEqual(
            ee.position_score_at_word("물건이나 카페 등", "등", sentence, 4), 0.0)
        self.assertEqual(
            ee.position_score_at_word("물건이나 카페 등", "등", sentence, 7), 1.0)

    def test_does_not_reuse_second_deung_edit_for_first_deung(self):
        sentence = "동방신기나 슈퍼주니어나 EXO 등 물건이나 카페 등 많이 있습니다."
        refs = (
            {
                "어절_번호": 4, "원어절": "등", "교정어절": "등의",
                "교정어절_원주석": "등의", "오류양상들": "OM", "오류층위들": "",
                "어간없음": False,
            },
            {
                "어절_번호": 7, "원어절": "등", "교정어절": "등이",
                "교정어절_원주석": "등이", "오류양상들": "OM", "오류층위들": "",
                "어간없음": False,
            },
        )
        bot = [
            {"번호": 1, "고칠곳": "물건이나 카페 등", "이렇게써요": "굿즈나 카페가"},
            {"번호": 2, "고칠곳": "많이 있습니다", "이렇게써요": "많이 있어요"},
        ]
        with (
            patch.object(ee, "build_reference_edits", return_value=refs),
            patch.object(ee, "extract_chatbot_edits", return_value=bot),
            patch.object(ee, "unlabeled_corrections", return_value=frozenset()),
        ):
            cases = ee.build_edit_cases(12815, sentence, "x")
        first = next(c for c in cases if c["어절_번호"] == 4)
        second = next(c for c in cases if c["어절_번호"] == 7)
        self.assertEqual(first["auto_candidate"], ee.CAND_MISS)
        self.assertIsNone(first["챗봇_고칠곳"])
        self.assertEqual(second["auto_candidate"], ee.CAND_PARTIAL)
        self.assertEqual(second["챗봇_고칠곳"], "물건이나 카페 등")
        self.assertEqual(sum(c["어절_번호"] is None for c in cases), 1)


class MultipleReferenceExactEditTest(unittest.TestCase):
    def test_broad_bot_edit_exactly_applies_two_reference_edits(self):
        sentence = "내가 결혼하고 어머니에 되었다면 아이와 살고 싶다."
        refs = (
            {
                "어절_번호": 3, "원어절": "어머니에", "교정어절": "어머니가",
                "교정어절_원주석": "어머니가", "오류양상들": "REP", "오류층위들": "",
                "어간없음": False,
            },
            {
                "어절_번호": 4, "원어절": "되었다면", "교정어절": "된다면",
                "교정어절_원주석": "되ㄴ다면", "오류양상들": "REP", "오류층위들": "ST",
                "어간없음": False,
            },
        )
        bot = [{
            "번호": 1, "고칠곳": "어머니에 되었다면", "이렇게써요": "어머니가 된다면",
        }]
        with (
            patch.object(ee, "build_reference_edits", return_value=refs),
            patch.object(ee, "extract_chatbot_edits", return_value=bot),
            patch.object(ee, "unlabeled_corrections", return_value=frozenset()),
        ):
            cases = ee.build_edit_cases(18256, sentence, "x")
        self.assertEqual(len(cases), 2)
        self.assertTrue(all(c["auto_candidate"] == ee.CAND_EXACT for c in cases))
        self.assertTrue(all(c["챗봇_고칠곳"] == "어머니에 되었다면" for c in cases))


class DuplicateBotEditOmissionTest(unittest.TestCase):
    def test_drops_shorter_spelling_repeat_already_in_exact_edit(self):
        ref = {
            "어절_번호": 1, "원어절": "반보에는", "교정어절": "반포는",
            "교정어절_원주석": "반포는", "오류양상들": "ADD;MIF", "오류층위들": "",
            "어간없음": False,
        }
        bot = [
            {"번호": 1, "고칠곳": "반보에는", "이렇게써요": "반포는"},
            {"번호": 2, "고칠곳": "반보", "이렇게써요": "반포"},
        ]
        with (
            patch.object(ee, "build_reference_edits", return_value=(ref,)),
            patch.object(ee, "extract_chatbot_edits", return_value=bot),
            patch.object(ee, "unlabeled_corrections", return_value=frozenset()),
        ):
            cases = ee.build_edit_cases(12833, "반보에는 한강 옆에 있습니다.", "x")
        self.assertEqual(len(cases), 1)
        self.assertEqual(cases[0]["auto_candidate"], ee.CAND_EXACT)
        self.assertEqual(cases[0]["챗봇_고칠곳"], "반보에는")


class SameSurfaceReferenceTest(unittest.TestCase):
    def test_links_same_position_bot_edit_to_review_case(self):
        sentence = "광알리에서 사진을 많이 찍었어요"
        ref = {
            "어절_번호": 1, "원어절": "광알리에서", "교정어절": "광알리에서",
            "교정어절_원주석": "광알리에서", "오류양상들": "MIF", "오류층위들": "",
            "어간없음": False,
        }
        bot = [{"번호": 1, "고칠곳": "광알리에서", "이렇게써요": "광안리에서"}]
        with (
            patch.object(ee, "build_reference_edits", return_value=(ref,)),
            patch.object(ee, "extract_chatbot_edits", return_value=bot),
            patch.object(ee, "unlabeled_corrections", return_value=frozenset()),
        ):
            cases = ee.build_edit_cases(16480, sentence, "x")
        self.assertEqual(len(cases), 1)
        self.assertEqual(cases[0]["auto_candidate"], ee.CAND_REVIEW)
        self.assertEqual(cases[0]["챗봇_고칠곳"], "광알리에서")
        self.assertEqual(cases[0]["챗봇_이렇게써요"], "광안리에서")


class ExtractChatbotEditsTest(unittest.TestCase):
    def test_drops_noop_item_and_keeps_real_edit(self):
        response = """1) 🔎 고칠 곳
[1] 고동학생
[2] 규칙이

2) ✅ 이렇게 써요
[1] 고등학생
[2] 규칙이

3) 📌 예시
[1] 예시
"""
        self.assertEqual(ee.extract_chatbot_edits(response), [{
            "번호": 1, "고칠곳": "고동학생", "이렇게써요": "고등학생",
        }])

    def test_all_noop_items_become_empty_edit_list(self):
        response = """1) 고칠 곳
[1] 규칙이

2) 이렇게 써요
[1] 규칙이

3) 예시
"""
        self.assertEqual(ee.extract_chatbot_edits(response), [])


if __name__ == "__main__":
    unittest.main()
