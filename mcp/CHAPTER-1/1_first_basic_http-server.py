from fastmcp import FastMCP

mcp = FastMCP()

@mcp.tool
def fetch_data():
    "This tool is used to fetch the data"
    return {"data" : "fetched data successfully."}


@mcp.tool
def process_data():
    "This tool is used to process the data"
    return {"data" : "processed data successfully."}

if __name__ == "__main__":
    mcp.run(transport = "streamable-http" , host = "0.0.0.0" , port = 8050)