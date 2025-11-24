import streamlit as st
import google.generativeai as genai
import tempfile
import os
import json
from newspaper import Article
from gtts import gTTS

# --- 初期設定 ---
st.set_page_config(page_title="Gemini English Trainer", layout="wide")

# 1. APIキーの自動読み込み
if "GOOGLE_API_KEY" in st.secrets:
    api_key = st.secrets["GOOGLE_API_KEY"]
else:
    api_key = st.sidebar.text_input("Google AI Studio API Key", type="password")

if not api_key:
    st.warning("APIキーが設定されていません。")
    st.stop()

genai.configure(api_key=api_key)
model = genai.GenerativeModel('gemini-2.0-flash')

# セッション状態
if 'step' not in st.session_state: st.session_state.step = 1
if 'article' not in st.session_state: st.session_state.article = ""
if 'pronunciation_result' not in st.session_state: st.session_state.pronunciation_result = None
if 'qa_history' not in st.session_state: st.session_state.qa_history = []
if 'current_q_index' not in st.session_state: st.session_state.current_q_index = 0
if 'questions' not in st.session_state: st.session_state.questions = []
if 'current_qa_feedback' not in st.session_state: st.session_state.current_qa_feedback = None

st.title("🗣️ Gemini Real News Trainer")

# --- Step 1: 記事取得 ---
if st.session_state.step == 1:
    st.header("Step 1: 記事の準備")
    tab1, tab2 = st.tabs(["URLから取得", "テキスト貼り付け"])
    
    with tab1:
        url = st.text_input("URL (CNN, BBC, etc.)")
        if st.button("記事を読み込む"):
            if url:
                try:
                    with st.spinner("抽出中..."):
                        article = Article(url)
                        article.download()
                        article.parse()
                        st.session_state.article = article.text
                        if len(st.session_state.article) < 100:
                            st.error("記事取得失敗。テキスト貼り付けを試してください。")
                        else:
                            st.session_state.step = 2
                            st.rerun()
                except Exception as e:
                    st.error(f"エラー: {e}")
    with tab2:
        manual_text = st.text_area("テキスト貼り付け")
        if st.button("開始"):
            if manual_text:
                st.session_state.article = manual_text
                st.session_state.step = 2
                st.rerun()

# --- Step 2: 音読 & 発音クリニック ---
elif st.session_state.step == 2:
    st.header("Step 2: 音読クリニック")
    
    col1, col2 = st.columns([1, 1])
    with col1:
        st.write("👇 録音して採点ボタンを押してください")
        audio_value = st.audio_input("録音")
    with col2:
        st.caption("課題テキスト")
        st.text_area("", st.session_state.article, height=200)

    if audio_value:
        st.audio(audio_value)
        if st.button("採点する"):
            with st.spinner("詳細分析中..."):
                with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as tmp_file:
                    tmp_file.write(audio_value.getvalue())
                    tmp_path = tmp_file.name

                myfile = genai.upload_file(tmp_path)
                
                # ローマ字禁止指示
                prompt = f"""
                Analyze the user's reading of the text below.
                Target Text: {st.session_state.article}
                
                Output JSON format:
                {{
                    "score": 85,
                    "mispronounced_words": ["word1", "word2"],
                    "feedback": "Overall feedback in Japanese (NO ROMAJI)..."
                }}
                
                Rules:
                1. "mispronounced_words" should list words that were hard to understand.
                2. "feedback" must be in natural Japanese. Do NOT use Romaji.
                """
                response = model.generate_content(
                    [myfile, prompt], 
                    generation_config={"response_mime_type": "application/json"}
                )
                st.session_state.pronunciation_result = json.loads(response.text)
                os.remove(tmp_path)

    if st.session_state.pronunciation_result:
        res = st.session_state.pronunciation_result
        st.write("---")
        st.subheader(f"スコア: {res['score']} / 100")
        st.info(res['feedback'])
        
        if res['mispronounced_words']:
            st.warning("⚠️ 改善できる単語")
            cols = st.columns(3)
            for i, word in enumerate(res['mispronounced_words']):
                with cols[i % 3]:
                    st.write(f"**{word}**")
                    word_tts = gTTS(word, lang='en')
                    word_file = f"word_{i}.mp3"
                    word_tts.save(word_file)
                    st.audio(word_file)
        
        st.write("---")
        if st.button("Step 3（単語学習）へ"):
            st.session_state.step = 3
            st.rerun()

# --- Step 3: 単語学習 ---
elif st.session_state.step == 3:
    st.header("Step 3: 単語チェック")
    col1, col2 = st.columns([2, 1])
    with col1:
        st.text_area("記事", st.session_state.article, height=400)
    with col2:
        word_query = st.text_input("わからない単語を入力")
        if word_query:
            prompt = f"""
            Context: "{st.session_state.article}"
            Word: "{word_query}"
            Output: 【意味】... 【文脈】... (Japanese, concise, NO ROMAJI)
            """
            response = model.generate_content(prompt)
            st.info(response.text)

        st.write("---")
        if st.button("Step 4（Q&A）へ"):
            with st.spinner("質問生成中..."):
                prompt = f"""
                Generate 5 English questions based on the article:
                1-4: Fact-based comprehension.
                5: Opinion/Discussion question.
                Output JSON: ["Q1", "Q2", "Q3", "Q4", "Q5"]
                Article: {st.session_state.article}
                """
                response = model.generate_content(prompt, generation_config={"response_mime_type": "application/json"})
                st.session_state.questions = json.loads(response.text)
                st.session_state.step = 4
                st.rerun()

# --- Step 4: Q&A (重複削除版) ---
elif st.session_state.step == 4:
    st.header("Step 4: ディスカッション")
    
    col_qa, col_art = st.columns([1, 1])
    
    with col_art:
        st.info("📰 **Reference Article**")
        st.markdown(f"<div style='height: 400px; overflow-y: scroll;'>{st.session_state.article}</div>", unsafe_allow_html=True)

    with col_qa:
        questions = st.session_state.questions
        idx = st.session_state.current_q_index
        
        if idx < len(questions):
            q_text = questions[idx]
            st.subheader(f"Q{idx + 1}")
            
            tts = gTTS(q_text, lang='en')
            tts.save("q.mp3")
            st.write("👂 **Question Audio**")
            st.audio("q.mp3")
            
            with st.expander("質問文を見る"):
                st.markdown(f"**{q_text}**")

            st.write("👇 **Your Answer**")
            qa_audio = st.audio_input("回答録音", key=f"qa_{idx}")
            
            if qa_audio and st.session_state.current_qa_feedback is None:
                if st.button("採点する"):
                    with st.spinner("評価中..."):
                        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as f:
                            f.write(qa_audio.getvalue())
                            tmp_path = f.name
                        
                        myfile = genai.upload_file(tmp_path)
                        
                        # 重複排除のための強力なプロンプト
                        prompt = f"""
                        Context: {st.session_state.article}
                        Question: {q_text}
                        Instruction: Evaluate user's audio answer.
                        
                        Output Format (Use these headers):
                        ### 判定: (Correct / Incorrect / Partially Correct)
                        ### 内容の評価: (Japanese feedback)
                        ### 英語表現のアドバイス: (Japanese feedback)
                        ### 模範回答例: (Ideally phrasing in English)

                        Constraints:
                        1. Reply in Japanese.
                        2. Do NOT use Romaji.
                        3. Do NOT include a "Japanese Translation" section. Write the feedback ONCE in Japanese.
                        """
                        response = model.generate_content([myfile, prompt])
                        st.session_state.current_qa_feedback = response.text
                        os.remove(tmp_path)
                        st.rerun()

            if st.session_state.current_qa_feedback:
                st.success("フィードバック")
                st.markdown(st.session_state.current_qa_feedback)
                if st.button("次の問題へ", type="primary"):
                    st.session_state.current_qa_feedback = None
                    st.session_state.current_q_index += 1
                    st.rerun()
        else:
            st.success("全問終了！お疲れ様でした。")
            if st.button("最初に戻る"):
                for k in list(st.session_state.keys()): del st.session_state[k]
                st.rerun()