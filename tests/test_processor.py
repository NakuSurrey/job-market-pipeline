from src.processor import build_synonym_map


def test_synonym_map_basic():
    """Test that synonym map correctly maps synonyms to canonical names."""
    
    fake_skill_data = {
        "skills": [
            {"name": "React", "synonyms": ["ReactJS", "React.js"]},
            {"name": "Node.js", "synonyms": ["NodeJS", "node"]},
        ]
    }
    
    syn_map = build_synonym_map(fake_skill_data)
    
    assert syn_map["reactjs"] == "React"
    assert syn_map["react.js"] == "React"
    assert syn_map["react"] == "React"
    assert syn_map["nodejs"] == "Node.js"
    assert syn_map["node"] == "Node.js"
    assert syn_map["node.js"] == "Node.js"
    
    print("All synonym map tests passed!")


if __name__ == "__main__":
    test_synonym_map_basic()
