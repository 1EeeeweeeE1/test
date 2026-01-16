import streamlit as st
import pandas as pd
import re
import io
import plotly.express as px
from pathlib import Path
from zipfile import ZipFile

# --- 1. 系统初始化与 Session 状态管理 ---
# Session State 用于在 Streamlit 刷新页面（如点击按钮、切换导航）时持久化存储数据
if 'roster_df' not in st.session_state:
    st.session_state.roster_df = None  # 存储处理后的花名册 DataFrame
if 'assignment_list' not in st.session_state:
    st.session_state.assignment_list = []  # 存储作业名称列表
if 'submission_records' not in st.session_state:
    st.session_state.submission_records = {}  # 核心存储格式: {作业名: {学号: [文件名1, 文件名2]}}

# 设置网页配置：标题及宽屏模式
st.set_page_config(page_title="全能作业管理系统", layout="wide")


# --- 2. 核心逻辑工具函数 ---

def get_files_from_zip(zip_file, target_exts):
    """
    递归提取 ZIP 压缩包内符合后缀要求的所有文件名。
    支持深度嵌套结构，会自动过滤 macOS 系统产生的干扰文件。
    """
    found_files = []
    with ZipFile(zip_file, 'r') as z:
        for f_path in z.namelist():
            # 过滤常见的系统缓存文件夹和隐藏文件
            if f_path.startswith('__MACOSX') or f_path.endswith('/') or '.DS_Store' in f_path:
                continue
            # 检查文件后缀是否在用户允许的列表中
            if any(f_path.lower().endswith(ext) for ext in target_exts):
                # Path(f_path).name 仅提取文件名，忽略内部复杂的路径层级
                found_files.append(Path(f_path).name)
    return found_files


def extract_id(filename, length):
    """
    使用正则表达式从文件名字符串中寻找连续的 N 位数字（学号）。
    无论学号在文件名的开头、中间还是末尾，均可精准识别。
    """
    match = re.search(rf'\d{{{length}}}', filename)
    return match.group() if match else None


# --- 3. 左侧导航栏设计 ---
with st.sidebar:
    st.title("🎓 教学管理导航")
    # 动态构建导航菜单，包含基础管理页和用户手动创建的作业页
    menu_options = ["🏠 班级数据库", "⚙️ 管理作业项"] + [f"📂 {name}" for name in st.session_state.assignment_list]
    page = st.radio("前往页面：", menu_options)

    st.divider()
    st.header("⚙️ 全局识别设置")
    # 设置匹配规则，这对后续所有页面的文件识别都生效
    id_len = st.number_input("学号匹配位数", min_value=1, value=9, help="通常为 9 位或 10 位学号")
    target_exts = st.multiselect(
        "允许的作业后缀",
        [".py", ".ipynb", ".pdf", ".docx", ".zip", ".rar", ".txt"],
        default=[".py", ".ipynb", ".pdf"]
    )

# --- 4. 页面内容分发逻辑 ---

# 页面 A: 班级数据库 - 负责花名册的清洗、自动探测与手动核对
if page == "🏠 班级数据库":
    st.header("🏠 班级花名册管理")
    roster_file = st.file_uploader("上传花名册 (Excel/CSV)", type=["xlsx", "xls", "csv"])

    if roster_file:
        # 判断编码和格式，读取原始数据（不带表头，方便手动指定）
        ext = roster_file.name.split('.')[-1].lower()
        if ext == 'csv':
            try:
                df_raw = pd.read_csv(roster_file, header=None, encoding='utf-8')
            except:
                roster_file.seek(0)
                df_raw = pd.read_csv(roster_file, header=None, encoding='gbk')
        else:
            df_raw = pd.read_excel(roster_file, header=None)

        st.divider()
        st.subheader("🛠️ 花名册解析校准")

        # 智能探测逻辑：在前15行中搜索含有“学号”字眼的行，作为默认表头位置
        auto_header_idx = 0
        for i in range(min(15, len(df_raw))):
            if df_raw.iloc[i].astype(str).str.contains('学号').any():
                auto_header_idx = i
                break

        # 允许用户微调表头行，跳过前几行无关描述信息
        header_row_idx = st.selectbox("哪一行是真实的表头？", range(min(20, len(df_raw))), index=auto_header_idx)

        # 数据切片：保留表头及其之后的数据
        temp_df = df_raw.iloc[header_row_idx:].copy()
        temp_df.columns = temp_df.iloc[0]  # 将选定行设为列名
        temp_df = temp_df[1:].reset_index(drop=True)  # 去掉表头行并重置行索引
        temp_df = temp_df.dropna(how='all', axis=1)  # 剔除全空列

        # 自动/手动指定关键数据列
        auto_id_col = next((c for c in temp_df.columns if '学号' in str(c)), temp_df.columns[0])
        auto_name_col = next((c for c in temp_df.columns if '姓名' in str(c)),
                             temp_df.columns[1] if len(temp_df.columns) > 1 else temp_df.columns[0])

        c1, c2 = st.columns(2)
        with c1:
            id_col = st.selectbox("确认【学号】列：", temp_df.columns, index=list(temp_df.columns).index(auto_id_col))
        with c2:
            name_col = st.selectbox("确认【姓名】列：", temp_df.columns, index=list(temp_df.columns).index(auto_name_col))

        st.write("🔍 当前选定数据预览 (前5行):")
        st.dataframe(temp_df[[id_col, name_col]].head(5).astype(str), use_container_width=True)

        # 最终确认并保存到 Session State
        if st.button("💾 确认并保存花名册数据"):
            final_df = temp_df[[id_col, name_col]].copy()
            final_df.columns = ['学号', '姓名']
            final_df['学号'] = final_df['学号'].astype(str).str.strip()
            final_df = final_df[final_df['学号'] != 'nan']  # 过滤脏数据
            st.session_state.roster_df = final_df
            st.success(f"成功导入 {len(final_df)} 名学生数据！")
            st.rerun()

    if st.session_state.roster_df is not None:
        st.write("---")
        st.info("当前已生效花名册：")
        st.dataframe(st.session_state.roster_df, use_container_width=True)

# 页面 B: 管理作业项 - 负责作业任务的增删
elif page == "⚙️ 管理作业项":
    st.header("⚙️ 教学任务规划")
    new_task = st.text_input("新建作业/实验名称 (例如：实验1-循环结构)")
    if st.button("➕ 创建新页面"):
        if new_task and new_task not in st.session_state.assignment_list:
            st.session_state.assignment_list.append(new_task)
            st.session_state.submission_records[new_task] = {}  # 初始化该任务的存储空间
            st.rerun()

    st.divider()
    st.subheader("已创建的作业项")
    for name in st.session_state.assignment_list:
        c1, c2 = st.columns([5, 1])
        c1.write(f"📌 {name}")
        if c2.button("🗑️ 删除", key=f"del_{name}"):
            st.session_state.assignment_list.remove(name)
            del st.session_state.submission_records[name]
            st.rerun()

# 页面 C: 动态作业详情页 - 负责具体的作业文件核对与结果下载
elif page.startswith("📂 "):
    cur_job = page.replace("📂 ", "")
    st.header(f"作业核对：{cur_job}")

    if st.session_state.roster_df is None:
        st.error("请先到【班级数据库】上传并保存花名册")
    else:
        # 支持多文件上传：可以是几十个源文件，也可以是一个包含所有文件的 ZIP
        uploaded_files = st.file_uploader(f"上传文件或 ZIP 包", accept_multiple_files=True)

        if uploaded_files:
            current_records = {}  # 临时容器
            for f in uploaded_files:
                # 场景 1：如果上传的是压缩包，执行深度解压识别
                if f.name.lower().endswith('.zip'):
                    internal_names = get_files_from_zip(f, target_exts)
                    for iname in internal_names:
                        sid = extract_id(iname, id_len)
                        if sid:
                            if sid not in current_records: current_records[sid] = []
                            current_records[sid].append(iname)
                # 场景 2：如果是零散的作业文件
                else:
                    if any(f.name.lower().endswith(ext) for ext in target_exts):
                        sid = extract_id(f.name, id_len)
                        if sid:
                            if sid not in current_records: current_records[sid] = []
                            current_records[sid].append(f.name)
            # 将本次上传的识别结果同步到全局存储
            st.session_state.submission_records[cur_job] = current_records

        # --- 结果计算与展示 ---
        records = st.session_state.submission_records.get(cur_job, {})
        roster = st.session_state.roster_df
        all_ids = set(roster['学号'])
        sub_ids = set(records.keys()) & all_ids  # 已交且在花名册内的人
        missing_ids = all_ids - sub_ids  # 缺交的人

        st.divider()
        c1, c2 = st.columns(2)
        with c1:
            # 数据可视化：提交比例饼图
            fig = px.pie(values=[len(sub_ids), len(missing_ids)], names=['已交', '未交'],
                         color_discrete_sequence=['#2ecc71', '#e74c3c'], hole=0.4)
            st.plotly_chart(fig)
        with c2:
            st.metric("实交人数", f"{len(sub_ids)}人")
            st.metric("缺交人数", f"{len(missing_ids)}人")

        # 结果分类标签页
        t1, t2 = st.tabs(["❌ 未交清单", "✅ 已交详情"])

        with t1:
            if missing_ids:
                missing_df = roster[roster['学号'].isin(missing_ids)]
                st.table(missing_df)

                # --- 功能：未交名单导出为 Excel 内存流 ---
                output = io.BytesIO()
                with pd.ExcelWriter(output, engine='openpyxl') as writer:
                    missing_df.to_excel(writer, index=False, sheet_name='未提交名单')

                st.download_button(
                    label="📥 导出未交名单 (Excel)",
                    data=output.getvalue(),
                    file_name=f"{cur_job}_未提交名单.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )
            else:
                st.success("🎉 太棒了！本作业全员已交齐。")

        with t2:
            # 构建已交数据明细表，展示每个学号对应提交的所有文件名（支持一人多传）
            s_data = [{"学号": s, "姓名": roster[roster['学号'] == s]['姓名'].values[0], "识别文件": ", ".join(records[s])} for s in
                      sub_ids]
            st.dataframe(pd.DataFrame(s_data), use_container_width=True)