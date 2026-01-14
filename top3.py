import re
import unicodedata
import networkx as nx
import random


def normalize_label(val):
    """
    Transforme une URI ou un littéral en label normalisé :
    - Extrait le dernier fragment si URI
    - Convertit en minuscule
    - Remplace les tirets, underscores, et camelCase par des espaces
    - Supprime accents et ponctuations
    - Trim des espaces

    Retourne un str.
    """
    val = str(val)

    # Si c'est une URI avec <...>, on l'enlève
    if val.startswith("<") and val.endswith(">"):
        val = val[1:-1]

    # Garde le dernier fragment d'URI
    if "/" in val:
        val = val.rsplit("/", 1)[-1]

    # Remplace underscore, tirets, etc.
    val = re.sub(r"[_\-]", " ", val)

    # Sépare camelCase → camel case
    val = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", val)

    # Supprime accents
    val = unicodedata.normalize('NFKD', val).encode('ASCII', 'ignore').decode('utf-8')

    # Tout en minuscules + trim
    val = val.lower().strip()

    # Optionnel : collapse multiple spaces
    val = re.sub(r"\s+", " ", val)

    return val


def create_filtered_user_course_topic_subgraph(G, user_node, valid_courses, recommended_course_node):
    """
    Crée un sous-graphe filtré contenant l'utilisateur, les cours HighInterest,
    le cours recommandé et les topics de connaissance pertinents.
    """
    nodes_in_subgraph = {user_node}
    edges_in_subgraph = []
    relevant_topics = set()

    # Identifier les topics liés au cours recommandé
    recommended_topics = set(topic for topic in G.neighbors(recommended_course_node) 
                            if "cso.kmi.open.ac.uk/topics" in topic)

    # Ajouter les cours HighInterest et leurs topics
    for course in valid_courses:
        if G.has_edge(user_node, course):
            nodes_in_subgraph.add(course)
            edge_data = G.get_edge_data(user_node, course)
            edges_in_subgraph.append((user_node, course, edge_data))
            
            # Ajouter les arêtes hasKnowledgeTopic et isKnowledgeTopicOf
            for topic in G.neighbors(course):
                if topic in recommended_topics:
                    relevant_topics.add(topic)
                    nodes_in_subgraph.add(topic)
                    
                    if G.has_edge(course, topic):
                        edge_data = G.get_edge_data(course, topic)
                        edges_in_subgraph.append((course, topic, edge_data))
                    
                    if G.has_edge(topic, course):
                        edge_data = G.get_edge_data(topic, course)
                        edges_in_subgraph.append((topic, course, edge_data))

    # Ajouter le cours recommandé et ses topics
    nodes_in_subgraph.add(recommended_course_node)
    for topic in recommended_topics:
        nodes_in_subgraph.add(topic)
        
        if G.has_edge(recommended_course_node, topic):
            edge_data = G.get_edge_data(recommended_course_node, topic)
            edges_in_subgraph.append((recommended_course_node, topic, edge_data))
        
        if G.has_edge(topic, recommended_course_node):
            edge_data = G.get_edge_data(topic, recommended_course_node)
            edges_in_subgraph.append((topic, recommended_course_node, edge_data))

    # Créer le sous-graphe
    subgraph = nx.DiGraph()
    subgraph.add_edges_from((u, v, d) for u, v, d in edges_in_subgraph)
    
    return subgraph


def extract_three_paths(subgraph, user_node, recommended_course_node, max_length=7):
    """
    Extrait exactement 3 chemins:
      - Priorité aux chemins de longueurs différentes
      - Si <3 longueurs uniques existent, remplit avec des chemins supplémentaires
    """
    # Étape 1: Récupérer tous les chemins simples
    all_paths = list(nx.all_simple_paths(
        subgraph,
        source=user_node,
        target=recommended_course_node,
        cutoff=max_length
    ))

    if not all_paths:
        print(f"⚠️ Aucun chemin trouvé entre {user_node} et {recommended_course_node}")
        return []

    # Étape 2: Grouper les chemins par longueur (nombre d'arêtes)
    paths_by_length = {}
    for path in all_paths:
        length = len(path) - 1  # nombre d'arêtes
        if length not in paths_by_length:
            paths_by_length[length] = []
        paths_by_length[length].append(path)

    # Étape 3: Sélectionner un chemin par longueur unique (premier passage)
    selected_paths = []

    for length in sorted(paths_by_length.keys()):
        if len(selected_paths) >= 3:
            break
        chosen_path = random.choice(paths_by_length[length])
        selected_paths.append(chosen_path)

    # Étape 4: Si on a moins de 3 chemins, remplir avec des chemins supplémentaires
    if len(selected_paths) < 3:
        remaining_paths = [p for paths in paths_by_length.values() for p in paths]
        remaining_paths = [p for p in remaining_paths if p not in selected_paths]

        while len(selected_paths) < 3 and remaining_paths:
            chosen = random.choice(remaining_paths)
            selected_paths.append(chosen)
            remaining_paths.remove(chosen)

    # Étape 5: Convertir au format détaillé avec relations
    detailed_paths = []
    for path in selected_paths:
        path_with_relations = []
        for i in range(len(path) - 1):
            source = path[i]
            target = path[i + 1]
            predicate_uri = subgraph[source][target].get('label', 'UNKNOWN')
            predicate_label = normalize_label(predicate_uri)
            
            # Simplifier certains labels
            if predicate_label == "has knowledge topic":
                predicate_label = "knowledge topic"
            if predicate_label == "has difficulty level":
                predicate_label = "difficulty level"
            if predicate_label == "creator":
                predicate_label = "university"
            
            path_with_relations.append((source, predicate_label, target))
        
        detailed_paths.append(path_with_relations)

    return detailed_paths


def find_top3(G, user, course):
    """
    Trouve exactement 3 chemins entre l'utilisateur et le cours recommandé.
    Retourne un dict avec 3 chemins (ou moins si pas assez de chemins existent).
    """
    # Importer le graphe RDF global
    import __main__
    g = __main__.g
    
    # Nettoyer les URIs
    user = user.strip('<>')
    course = course.strip('<>')
    
    # Formater pour SPARQL
    if not user.startswith('http'):
        user_sparql = f"<https://coursera.graph.edu/{user}>"
        user_uri = f"https://coursera.graph.edu/{user}"
    else:
        user_uri = user
        user_sparql = f"<{user}>"
    
    if not course.startswith('http'):
        course_uri = f"https://coursera.graph.edu/{course}"
    else:
        course_uri = course
    
    # Récupérer les cours HighInterest de l'utilisateur
    valid_courses_query = f"""
    SELECT ?coursOK WHERE {{
        {user_sparql} <https://coursera.graph.edu/HighInterest> ?coursOK .
    }}
    """
    valid_courses = set()
    for row in g.query(valid_courses_query):
        valid_courses.add(str(row.coursOK))
    
    if not valid_courses:
        print(f"⚠️ L'utilisateur {user_sparql} n'a pas de cours HighInterest")
        return {}
    
    print(f"✓ {len(valid_courses)} cours HighInterest trouvés")
    
    # Créer le sous-graphe filtré
    subgraph = create_filtered_user_course_topic_subgraph(
        G, user_uri, valid_courses, course_uri
    )
    
    print(f"✓ Sous-graphe créé avec {subgraph.number_of_nodes()} nœuds et {subgraph.number_of_edges()} arêtes")
    
    # Extraire exactement 3 chemins
    detailed_paths = extract_three_paths(subgraph, user_uri, course_uri, max_length=7)
    
    if not detailed_paths:
        print(f"⚠️ Aucun chemin trouvé")
        return {}
    
    # Convertir au format JSON pour l'API - LIMITER À 3 CHEMINS MAX
    top3 = {}
    for idx, path_relations in enumerate(detailed_paths[:3], 1):  # [:3] garantit max 3 chemins
        path_details = []
        for source, relation, target in path_relations:
            path_details.append({
                'source': source,
                'relation': relation,
                'target': target
            })
        
        top3[f"path_{idx}"] = {
            'length': len(path_relations),
            'details': path_details
        }
    
    print(f"✓ Retourne {len(top3)} chemins")
    return top3