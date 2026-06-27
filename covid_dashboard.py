import streamlit as st
import pandas as pd
import plotly.express as px
from snowflake.snowpark import Session
from datetime import datetime

st.set_page_config(page_title="Dashboard COVID-19", layout="wide")

st.title("Dashboard COVID-19 - Our World in Data 📊")

# Credenciais carregadas do .streamlit/secrets.toml (nunca hardcoded no código)
connection_parameters = {
    "user": st.secrets["snowflake"]["user"],
    "password": st.secrets["snowflake"]["password"],
    "account": st.secrets["snowflake"]["account"],
    "warehouse": st.secrets["snowflake"]["warehouse"],
    "database": "TEST_DB",
    "schema": "PUBLIC",
    "role": st.secrets["snowflake"]["role"]
}

url = "https://raw.githubusercontent.com/owid/covid-19-data/master/public/data/owid-covid-data.csv"

st.sidebar.header("Controles")

if st.sidebar.button("🔄 Carregar/Atualizar Dados no Snowflake"):
    try:
        with st.spinner("Baixando dados de COVID-19..."):
            df = pd.read_csv(url)

            # Filtro simples para reduzir o tamanho antes de enviar ao Snowflake
            paises = ["Brazil", "United States", "India", "Germany", "South Africa", "Japan"]
            df = df[df["location"].isin(paises)]
            df = df[df["date"] >= "2021-01-01"]

            # Manter apenas as colunas necessárias para a atividade
            colunas = [
                "location",
                "date",
                "new_cases",
                "total_cases",
                "total_deaths",
                "people_vaccinated",
                "population"
            ]
            df = df[colunas]

            st.sidebar.success(f"✅ {df.shape[0]} linhas baixadas")

        with st.spinner("Enviando para Snowflake..."):
            session = Session.builder.configs(connection_parameters).create()
            session.sql("CREATE DATABASE IF NOT EXISTS TEST_DB").collect()
            session.sql("USE DATABASE TEST_DB").collect()
            session.sql("USE SCHEMA PUBLIC").collect()
            session.write_pandas(df, "TB_COVID_OWID", auto_create_table=True, overwrite=True)
            session.close()
            st.sidebar.success("✅ Dados atualizados no Snowflake!")
            st.balloons()

    except Exception as e:
        st.sidebar.error(f"❌ Erro: {e}")

if st.sidebar.button("📊 Carregar Dashboard"):
    try:
        with st.spinner("Conectando ao Snowflake..."):
            session = Session.builder.configs(connection_parameters).create()
            session.sql("USE DATABASE TEST_DB").collect()
            session.sql("USE SCHEMA PUBLIC").collect()

            df = session.table("TB_COVID_OWID").to_pandas()
            session.close()

            # Normalizar nomes das colunas
            df.columns = df.columns.str.lower()

            # Converter coluna de data
            df["date"] = pd.to_datetime(df["date"], errors="coerce")

            st.session_state["df"] = df
            st.sidebar.success(f"✅ {len(df)} registros carregados")

    except Exception as e:
        st.sidebar.error(f"❌ Erro ao carregar: {e}")
        st.sidebar.error(f"Detalhes: {str(e)}")
        st.sidebar.info("💡 Se a tabela não existe ainda, clique primeiro em 'Carregar/Atualizar Dados no Snowflake'")

if "df" in st.session_state:
    df = st.session_state["df"]

    # DEBUG: Mostrar colunas disponíveis
    with st.expander("🔍 Ver Colunas Disponíveis"):
        st.write(list(df.columns))

    # FILTRO INTERATIVO
    paises_disponiveis = sorted(df["location"].dropna().unique())
    paises_selecionados = st.sidebar.multiselect(
        "Filtrar por país",
        options=paises_disponiveis,
        default=paises_disponiveis
    )

    df_filtrado = df[df["location"].isin(paises_selecionados)]

    # Pegar o último registro de cada país para os totais acumulados


    #df_ultimo = df_filtrado.sort_values("date").groupby("location").tail(1)
    # Pegar o último valor válido de cada país para os totais acumulados
    df_filtrado = df_filtrado.copy()

    colunas_acumuladas = [
        "total_cases",
        "total_deaths",
        "people_vaccinated",
        "population"
    ]

    for col in colunas_acumuladas:
        df_filtrado[col] = pd.to_numeric(df_filtrado[col], errors="coerce")

    df_filtrado = df_filtrado.sort_values(["location", "date"])

    df_filtrado[colunas_acumuladas] = (
        df_filtrado
        .groupby("location")[colunas_acumuladas]
        .ffill()
    )

    df_ultimo = df_filtrado.groupby("location").tail(1)
    # MÉTRICAS PRINCIPAIS
    col1, col2, col3, col4 = st.columns(4)

    with col1:
        total_casos = df_ultimo["total_cases"].sum()
        st.metric("Total de Casos", f"{total_casos:,.0f}")

    with col2:
        total_obitos = df_ultimo["total_deaths"].sum()
        st.metric("Total de Óbitos", f"{total_obitos:,.0f}")

    with col3:
        vacinados = df_ultimo["people_vaccinated"].sum()
        populacao = df_ultimo["population"].sum()
        perc_vacinados = (vacinados / populacao) * 100
        st.metric("Vacinados 1ª Dose", f"{perc_vacinados:.1f}%")

    with col4:
        qtd_paises = df_ultimo["location"].nunique()
        st.metric("Países analisados", qtd_paises)

    st.divider()

    tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
        "📈 Casos Novos",
        "📊 Total de Óbitos",
        "🥧 Proporção de Vacinados",
        "🔍 População × Total de casos",
        "📋 Dados Brutos",
        "🧾 Query SQL"
    ])

    with tab1:
        st.subheader("Evolução de casos novos por país")

        df_linha = df_filtrado.copy()

        df_linha["date"] = pd.to_datetime(df_linha["date"], errors="coerce")
        df_linha["new_cases"] = pd.to_numeric(df_linha["new_cases"], errors="coerce").fillna(0)

        # Criar coluna de mês para evitar aparência de histograma diário
        df_linha["mes"] = df_linha["date"].dt.to_period("M").dt.to_timestamp()

        casos_mes = (
            df_linha
            .groupby(["mes", "location"])["new_cases"]
            .sum()
            .reset_index()
            .sort_values(["location", "mes"])
        )

        fig1 = px.line(
            casos_mes,
            x="mes",
            y="new_cases",
            color="location",
            title="Evolução mensal de casos novos por país",
            labels={
                "mes": "Data",
                "new_cases": "Casos novos",
                "location": "País"
            }
        )

        fig1.update_traces(line_width=3)

        st.plotly_chart(fig1, use_container_width=True)

    with tab2:
        st.subheader("Total de óbitos por país")

        obitos_por_pais = (
        df_ultimo[["location", "total_deaths"]]
        .fillna(0)
        .sort_values("total_deaths", ascending=False)
        )

        fig2 = px.bar(
            obitos_por_pais,
            x="location",
            y="total_deaths",
            title="Total de óbitos por país",
            labels={
                "location": "País",
                "total_deaths": "Total de óbitos"
            }
        )

        st.plotly_chart(fig2, use_container_width=True)

    with tab3:
        st.subheader("Proporção de vacinados com 1 dose")

        vacinacao = df_ultimo[["location", "people_vaccinated"]].copy()
        vacinacao["people_vaccinated"] = vacinacao["people_vaccinated"].fillna(0)
        vacinacao = vacinacao[vacinacao["people_vaccinated"] > 0]

        fig3 = px.pie(
            vacinacao,
            values="people_vaccinated",
            names="location",
            title="Proporção de pessoas vacinadas com 1 dose"
        )

        st.plotly_chart(fig3, use_container_width=True)


    with tab4:
        st.subheader("População × Total de casos")

        df_scatter = df_ultimo[["location", "population", "total_cases"]].copy()

        df_scatter["population"] = pd.to_numeric(df_scatter["population"], errors="coerce").fillna(0)
        df_scatter["total_cases"] = pd.to_numeric(df_scatter["total_cases"], errors="coerce").fillna(0)

        df_scatter = df_scatter[
            (df_scatter["population"] > 0) &
            (df_scatter["total_cases"] > 0)
        ]

        fig4 = px.scatter(
            df_scatter,
            x="population",
            y="total_cases",
            color="location",
            hover_name="location",
            title="População × Total de casos",
            labels={
                "population": "População",
                "total_cases": "Total de casos",
                "location": "País"
            }
        )

        fig4.update_traces(marker=dict(size=14))

        st.plotly_chart(fig4, use_container_width=True)

    with tab5:
        st.subheader("Dados Brutos")

        num_linhas = st.slider("Linhas a exibir", 10, 1000, 100)

        st.dataframe(df_filtrado.head(num_linhas), use_container_width=True)

        csv = df_filtrado.to_csv(index=False).encode("utf-8")

        st.download_button(
            label="📥 Download CSV",
            data=csv,
            file_name=f"covid_data_{datetime.now().strftime('%Y%m%d')}.csv",
            mime="text/csv",
        )


    with tab6:
        st.subheader("Query SQL no Snowflake")

        st.write("Digite uma consulta SQL para executar na tabela `TB_COVID_OWID`.")

        consulta_sql = st.text_area(
            "Consulta SQL",
            value="""
                SELECT *
                FROM TB_COVID_OWID
                WHERE "location" = 'Brazil'
                ORDER BY "date" DESC
                LIMIT 20
            """,
            height=220
        )

        if st.button("▶️ Executar Query SQL"):
            try:
                if not consulta_sql.strip().lower().startswith("select"):
                    st.error("Por segurança, use apenas consultas SELECT.")
                else:
                    with st.spinner("Executando consulta no Snowflake..."):
                        session = Session.builder.configs(connection_parameters).create()
                        session.sql("USE DATABASE TEST_DB").collect()
                        session.sql("USE SCHEMA PUBLIC").collect()

                        df_query = session.sql(consulta_sql).to_pandas()

                        session.close()

                    st.success("✅ Consulta executada com sucesso!")
                    st.dataframe(df_query, use_container_width=True)

                    csv_query = df_query.to_csv(index=False).encode("utf-8")

                    st.download_button(
                        label="📥 Download resultado SQL",
                        data=csv_query,
                        file_name=f"resultado_sql_{datetime.now().strftime('%Y%m%d')}.csv",
                        mime="text/csv"
                    )

            except Exception as e:
                st.error(f"❌ Erro ao executar a query: {e}")
    
else:
    st.info("👈 Clique em 'Carregar/Atualizar Dados no Snowflake' primeiro (só na primeira vez), depois em 'Carregar Dashboard'")
