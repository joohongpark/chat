import pandas as pd
import os


def create_sample_data():
    """테스트용 샘플 엑셀 파일을 생성합니다."""

    # 샘플 데이터 생성
    sample_data = {
        "질문": [
            "챗봇은 어떻게 만드나요?",
            "RAG란 무엇인가요?",
            "Gemini API 키는 어디서 발급받나요?",
            "Streamlit은 무엇인가요?",
            "Vector Database가 뭔가요?",
            "프롬프트 엔지니어링이란?",
            "Few-shot 학습은 어떻게 작동하나요?",
            "Chroma DB의 장점은 무엇인가요?",
            "임베딩이란 무엇인가요?",
            "챗봇 성능을 개선하려면 어떻게 해야 하나요?",
        ],
        "답변": [
            "Python과 Streamlit을 사용하여 간단하게 만들 수 있습니다. Gemini API를 활용하면 더욱 강력한 챗봇을 구축할 수 있어요. RAG 기술을 추가하면 특정 데이터를 기반으로 답변하는 전문 챗봇을 만들 수 있습니다.",
            "RAG는 Retrieval-Augmented Generation의 줄임말로, 검색된 정보를 바탕으로 답변을 생성하는 AI 기술입니다. 먼저 관련 문서를 검색하고, 그 내용을 참고하여 더 정확하고 맥락에 맞는 답변을 생성합니다.",
            "Google AI Studio(https://makersuite.google.com/app/apikey)에서 무료로 Gemini API 키를 발급받을 수 있습니다. Google 계정으로 로그인 후 API 키를 생성하면 됩니다.",
            "Streamlit은 Python으로 빠르게 웹 앱을 만들 수 있는 프레임워크입니다. 데이터 과학자나 ML 엔지니어가 복잡한 웹 개발 지식 없이도 인터랙티브한 웹 애플리케이션을 만들 수 있게 해줍니다.",
            "Vector Database는 고차원 벡터 데이터를 효율적으로 저장하고 검색할 수 있는 데이터베이스입니다. AI 임베딩을 저장하고 유사도 검색을 수행하는 데 최적화되어 있습니다.",
            "프롬프트 엔지니어링은 AI 모델이 원하는 결과를 출력하도록 입력 프롬프트를 설계하고 최적화하는 기술입니다. 명확한 지시사항, 예시 제공, 역할 설정 등의 기법을 사용합니다.",
            "Few-shot 학습은 몇 개의 예시만으로 AI 모델이 새로운 작업을 학습하는 방법입니다. 프롬프트에 원하는 형태의 질문-답변 예시를 포함시켜 모델이 패턴을 학습하도록 합니다.",
            "Chroma DB는 설치와 사용이 간단하고, 로컬에서 실행 가능하며, Python과의 통합이 원활합니다. 또한 무료로 사용할 수 있어 프로토타입 개발에 매우 적합합니다.",
            "임베딩은 텍스트나 이미지 같은 데이터를 고차원 벡터로 변환한 것입니다. 의미적으로 유사한 데이터는 벡터 공간에서도 가까운 위치에 놓이게 되어 유사도 검색이 가능해집니다.",
            "더 많은 고품질 데이터 추가, 청크 크기 조정, 유사도 임계값 최적화, 프롬프트 개선, Few-shot 예시 추가 등의 방법으로 성능을 개선할 수 있습니다.",
        ],
        "카테고리": [
            "개발",
            "AI기술",
            "설정",
            "도구",
            "데이터베이스",
            "AI기술",
            "AI기술",
            "데이터베이스",
            "AI기술",
            "최적화",
        ],
        "태그": [
            "Python, Streamlit, 개발, 챗봇",
            "RAG, 검색, 생성, AI",
            "API, Gemini, Google, 설정",
            "Streamlit, 웹앱, Python, 프레임워크",
            "Vector, 데이터베이스, 임베딩, 검색",
            "프롬프트, 엔지니어링, AI, 최적화",
            "Few-shot, 학습, 예시, 프롬프트",
            "Chroma, 데이터베이스, 로컬, 무료",
            "임베딩, 벡터, 유사도, 변환",
            "성능, 최적화, 개선, 튜닝",
        ],
        "난이도": [
            "중급",
            "초급",
            "초급",
            "초급",
            "중급",
            "중급",
            "고급",
            "초급",
            "중급",
            "고급",
        ],
    }

    # DataFrame 생성
    df = pd.DataFrame(sample_data)

    # data 폴더 생성
    os.makedirs("data", exist_ok=True)

    # 엑셀 파일로 저장
    file_path = "data/sample_chatbot_faq.xlsx"
    df.to_excel(file_path, index=False)

    print(f"✅ 샘플 데이터가 '{file_path}'에 저장되었습니다!")
    print(f"📊 총 {len(df)}개의 FAQ 데이터가 포함되어 있습니다.")
    print("\n📋 데이터 미리보기:")
    print(df[["질문", "카테고리", "난이도"]].head())

    return file_path


if __name__ == "__main__":
    create_sample_data()
