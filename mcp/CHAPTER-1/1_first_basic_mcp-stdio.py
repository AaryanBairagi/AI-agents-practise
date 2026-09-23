from fastmcp import FastMCP

mcp = FastMCP()

@mcp.tool
def fetch_data():
    """Use this tool to fetch the data"""
    return {"data" : "Fetched Data !"}

     
@mcp.tool
def process_data():
    """Use this tool to process the data"""
    return {"preprocessed_data" : "Preprocessed Data !"};

if __name__ == "__main__" :
    mcp.run(transport = "stdio")