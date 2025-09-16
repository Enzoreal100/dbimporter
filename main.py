import os
import glob
import psycopg2
import sys
from dotenv import load_dotenv

load_dotenv()
DB_CONFIG = {
    "host": os.getenv("DB_HOST"),
    "dbname": os.getenv("DB_NAME"),
    "user": os.getenv("DB_USER"),
    "password": os.getenv("DB_PASS"),
    "port": os.getenv("DB_PORT", "5432")
}

PASTA_DOS_CSVS = os.getenv("CSV_FOLDER_PATH")

if not all(DB_CONFIG.values()):
    print("[ERRO FATAL] Variáveis de ambiente para o banco de dados não foram configuradas corretamente no arquivo .env.")
    print("           Verifique DB_HOST, DB_NAME, DB_USER, DB_PASS.")
    sys.exit(1)

if not PASTA_DOS_CSVS:
    print("[ERRO FATAL] A variável de ambiente CSV_FOLDER_PATH não foi definida no arquivo .env.")
    sys.exit(1)

TABELA_PRINCIPAL = 'sicar'
COLUNA_UNICA = '"CAR", "city", "uf"'


def fazer_upsert_de_arquivo(conexao, caminho_do_arquivo):
    tabela_temp = "temp_upsert_table"
    cursor = conexao.cursor()
    
    print(f"  - Criando tabela temporária: {tabela_temp}")
    
    sql_criar_temp_table = f"""
    CREATE TEMP TABLE {tabela_temp} (
        "CAR" TEXT, city TEXT, uf TEXT, mod_fiscal NUMERIC, num_area NUMERIC, coordinates json
    ) ON COMMIT DROP;
    """
    cursor.execute(sql_criar_temp_table)
    
    print(f"  - Carregando dados do CSV para a tabela temporária...")
    
    sql_copy = f"COPY {tabela_temp} FROM STDIN WITH (FORMAT CSV, DELIMITER ';', HEADER TRUE);"
    try:
        with open(caminho_do_arquivo, 'r', encoding='utf-8') as f:
            cursor.copy_expert(sql_copy, f)
    except Exception as e:
        print(f"\n[ERRO] Falha ao ler ou copiar o arquivo {os.path.basename(caminho_do_arquivo)}.")
        print(f"       Detalhe do erro: {e}")
        conexao.rollback()
        return

    print(f"  - Executando o UPSERT na tabela principal: {TABELA_PRINCIPAL}...")
    
    colunas_da_tabela = '("CAR", city, uf, mod_fiscal, num_area, coordinates)'
    colunas_para_atualizar = """
        mod_fiscal = EXCLUDED.mod_fiscal,
        num_area = EXCLUDED.num_area,
        coordinates = EXCLUDED.coordinates
    """

    sql_upsert = f"""
    WITH source_data AS (
        SELECT 
            *,
            ROW_NUMBER() OVER(PARTITION BY "CAR", city, uf ORDER BY "CAR", city, uf) as rn
        FROM {tabela_temp}
    )
    INSERT INTO {TABELA_PRINCIPAL} {colunas_da_tabela}
    SELECT "CAR", city, uf, mod_fiscal, num_area, coordinates::json
    FROM source_data
    WHERE rn = 1
    ON CONFLICT ({COLUNA_UNICA}) DO UPDATE SET
        {colunas_para_atualizar};
    """
    try:
        cursor.execute(sql_upsert)
        conexao.commit()
        print(f"  - UPSERT concluído com sucesso. {cursor.rowcount} linhas afetadas.")
    except Exception as e:
        print(f"\n[ERRO] Falha ao executar o UPSERT para o arquivo {os.path.basename(caminho_do_arquivo)}.")
        print(f"       Detalhe do erro: {e}")
        conexao.rollback()
        
    finally:
        cursor.close()


def main():
    if not os.path.isdir(PASTA_DOS_CSVS):
        print(f"[ERRO] A pasta especificada não foi encontrada: {PASTA_DOS_CSVS}")
        sys.exit(1)
        
    arquivos_csv = glob.glob(os.path.join(PASTA_DOS_CSVS, "*.csv"))
    
    if not arquivos_csv:
        print(f"[AVISO] Nenhum arquivo .csv foi encontrado na pasta: {PASTA_DOS_CSVS}")
        sys.exit(0)

    print(f"Encontrados {len(arquivos_csv)} arquivos CSV para processar.")
    
    conexao = None
    try:
        print("Conectando ao banco de dados PostgreSQL...")
        conexao = psycopg2.connect(**DB_CONFIG)
        print("Conexão bem-sucedida!")
        
        for i, arquivo in enumerate(arquivos_csv):
            print(f"\n[{i+1}/{len(arquivos_csv)}] Processando arquivo: {os.path.basename(arquivo)}")
            fazer_upsert_de_arquivo(conexao, arquivo)

    except psycopg2.Error as e:
        print(f"\n[ERRO DE BANCO DE DADOS] Não foi possível conectar ou executar a operação.")
        print(f"Detalhe do erro: {e}")
        
    finally:
        if conexao:
            conexao.close()
            print("\nConexão com o banco de dados fechada.")

if __name__ == "__main__":
    main()