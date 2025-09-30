#!/usr/bin/env python3

import torch
import torch.nn as nn
import torch.optim as optim
import json
import sys
import os
import re
import datetime
from collections import Counter
import argparse
import time


def clean_text(text):
    # Convert to lowercase
    text = text.lower()
    # Remove non-alphabetic characters except spaces
    text = re.sub(r'[^a-z\s]', '', text)
    # Split into words
    words = text.split()
    # Remove very short words (< 2 characters)
    words = [word for word in words if len(word) >= 2]
    return words


def build_vocabulary(abstracts, max_vocab_size=5000):
    print(f"Building vocabulary from abstracts...")
    all_words = []
    for abstract in abstracts:
        words = clean_text(abstract)
        all_words.extend(words)
    
    print(f"Found {len(all_words)} total words")
    
    # Counting word frequencies
    word_counts = Counter(all_words)
    most_common = word_counts.most_common(max_vocab_size - 1)  
    # Creating vocabulary mapping 
    vocab_to_idx = {"<UNK>": 0}
    idx_to_vocab = {0: "<UNK>"}
    
    for i, (word, count) in enumerate(most_common, 1):
        vocab_to_idx[word] = i
        idx_to_vocab[i] = word
    print(f"Vocabulary size: {len(vocab_to_idx)} words")
    
    return vocab_to_idx, idx_to_vocab, len(all_words)


def text_to_bow(text, vocab_to_idx):
    words = clean_text(text)
    bow = torch.zeros(len(vocab_to_idx))
    for word in words:
        idx = vocab_to_idx.get(word, 0)  
        bow[idx] += 1.0
    if bow.sum() > 0:
        bow = bow / bow.sum()
    
    return bow


class TextAutoencoder(nn.Module):
    
    def __init__(self, vocab_size, hidden_dim, embedding_dim):
        super().__init__()
        
        # Encoder: vocab_size → hidden_dim → embedding_dim
        self.encoder = nn.Sequential(
            nn.Linear(vocab_size, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, embedding_dim)
        )
        
        # Decoder: embedding_dim → hidden_dim → vocab_size  
        self.decoder = nn.Sequential(
            nn.Linear(embedding_dim, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, vocab_size),
            nn.Sigmoid()  
        )
    
    def forward(self, x):
        embedding = self.encoder(x)
        reconstruction = self.decoder(embedding)
        return reconstruction, embedding
    
    def count_parameters(self):
        return sum(p.numel() for p in self.parameters() if p.requires_grad)


def load_papers(input_file):
    print(f"Loading abstracts from {input_file}...")
    
    try:
        with open(input_file, 'r', encoding='utf-8') as f:
            papers = json.load(f)
        
        abstracts = []
        paper_ids = []        
        for paper in papers:
            if 'abstract' in paper and 'arxiv_id' in paper:
                abstracts.append(paper['abstract'])
                paper_ids.append(paper['arxiv_id'])
        
        print(f"Found {len(abstracts)} abstracts")
        return abstracts, paper_ids, papers
        
    except Exception as e:
        print(f"Error loading papers: {e}")
        sys.exit(1)


def create_batches(data, batch_size):
    for i in range(0, len(data), batch_size):
        yield data[i:i + batch_size]


def train_autoencoder(model, data_loader, epochs, device):
    criterion = nn.BCELoss()
    optimizer = optim.Adam(model.parameters(), lr=0.001)    
    print(f"\nTraining autoencoder...")
    start_time = time.time()
    
    model.train()
    for epoch in range(epochs):
        total_loss = 0.0
        num_batches = 0
        
        for batch in data_loader:
            batch_tensor = torch.stack(batch).to(device)
            
            optimizer.zero_grad()
            
            # Forward pass
            reconstruction, embedding = model(batch_tensor)
            loss = criterion(reconstruction, batch_tensor)
            
            # Backward pass
            loss.backward()
            optimizer.step()
            
            total_loss += loss.item()
            num_batches += 1
        
        avg_loss = total_loss / num_batches if num_batches > 0 else 0

        # Printing progress
        if (epoch + 1) % 10 == 0:
            print(f"Epoch {epoch + 1}/{epochs}, Loss: {avg_loss:.4f}")
    
    end_time = time.time()
    training_time = end_time - start_time    
    print(f"Training complete in {training_time:.1f} seconds")
    return avg_loss, training_time


def generate_embeddings(model, abstracts, paper_ids, vocab_to_idx, device):
    model.eval()
    embeddings_data = []    
    print("Generating embeddings...")
    
    with torch.no_grad():
        for abstract, paper_id in zip(abstracts, paper_ids):
            bow = text_to_bow(abstract, vocab_to_idx).unsqueeze(0).to(device)
            reconstruction, embedding = model(bow)
            criterion = nn.BCELoss()
            recon_loss = criterion(reconstruction, bow).item()

            # Storing embedding data
            embeddings_data.append({
                "arxiv_id": paper_id,
                "embedding": embedding.cpu().squeeze().tolist(),
                "reconstruction_loss": recon_loss
            })
    
    return embeddings_data


def save_outputs(model, vocab_to_idx, idx_to_vocab, total_words, embeddings_data, 
                training_log, output_dir):
    os.makedirs(output_dir, exist_ok=True)
    
    # model.pth 
    model_path = os.path.join(output_dir, 'model.pth')
    torch.save({
        'model_state_dict': model.state_dict(),
        'vocab_to_idx': vocab_to_idx,
        'model_config': {
            'vocab_size': len(vocab_to_idx),
            'hidden_dim': 256,  
            'embedding_dim': list(model.encoder.children())[-1].out_features
        }
    }, model_path)
    
    # embeddings.json 
    embeddings_path = os.path.join(output_dir, 'embeddings.json')
    with open(embeddings_path, 'w') as f:
        json.dump(embeddings_data, f, indent=2)
    
    # vocabulary.json 
    vocab_path = os.path.join(output_dir, 'vocabulary.json')
    vocab_data = {
        "vocab_to_idx": vocab_to_idx,
        "idx_to_vocab": idx_to_vocab,
        "vocab_size": len(vocab_to_idx),
        "total_words": total_words
    }
    with open(vocab_path, 'w') as f:
        json.dump(vocab_data, f, indent=2)
    
    # training_log.json 
    log_path = os.path.join(output_dir, 'training_log.json')
    with open(log_path, 'w') as f:
        json.dump(training_log, f, indent=2)
    
    print(f"\nOutput files saved to {output_dir}:")
    print(f"  - model.pth")
    print(f"  - embeddings.json")
    print(f"  - vocabulary.json")
    print(f"  - training_log.json")


def main():
    parser = argparse.ArgumentParser(description='Train text embeddings with autoencoders')
    parser.add_argument('input_file', help='Input papers JSON file')
    parser.add_argument('output_dir', help='Output directory for results')
    parser.add_argument('--epochs', type=int, default=50, help='Number of training epochs')
    parser.add_argument('--batch_size', type=int, default=32, help='Batch size for training')
    parser.add_argument('--vocab_size', type=int, default=5000, help='Maximum vocabulary size')
    parser.add_argument('--hidden_dim', type=int, default=256, help='Hidden layer dimension')
    parser.add_argument('--embedding_dim', type=int, default=64, help='Embedding dimension')
    
    args = parser.parse_args()
    if not os.path.exists(args.input_file):
        print(f"Error: Input file {args.input_file} not found")
        sys.exit(1)

    start_time = datetime.datetime.now()
    
    # Loading papers and build vocabulary
    abstracts, paper_ids, papers = load_papers(args.input_file)
    vocab_to_idx, idx_to_vocab, total_words = build_vocabulary(abstracts, args.vocab_size)
    
    # Creating model
    vocab_size = len(vocab_to_idx)
    model = TextAutoencoder(vocab_size, args.hidden_dim, args.embedding_dim)
    
    # Counting and verifying parameters
    total_params = model.count_parameters()
    print(f"\nModel architecture: {vocab_size} → {args.hidden_dim} → {args.embedding_dim} → {args.hidden_dim} → {vocab_size}")
    print(f"Total parameters: {total_params:,}")
    
    if total_params > 2_000_000:
        print(f" Parameter count {total_params:,} exceeds limit of 2,000,000")
        sys.exit(1)
    else:
        print(f" Parameter count {total_params:,} is under 2,000,000 limit")

    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    model.to(device)
    print(f"Using device: {device}")
    
    # Convert abstracts to bag-of-words tensors
    print("Converting abstracts to bag-of-words representations...")
    bow_data = []
    for abstract in abstracts:
        bow = text_to_bow(abstract, vocab_to_idx)
        bow_data.append(bow)
    data_loader = list(create_batches(bow_data, args.batch_size))
    
    # Training model
    final_loss, training_time = train_autoencoder(model, data_loader, args.epochs, device)
    
    # Generating embeddings
    embeddings_data = generate_embeddings(model, abstracts, paper_ids, vocab_to_idx, device)
    
    # Creating training log
    end_time = datetime.datetime.now()
    training_log = {
        "start_time": start_time.isoformat() + "Z",
        "end_time": end_time.isoformat() + "Z",
        "epochs": args.epochs,
        "final_loss": final_loss,
        "total_parameters": total_params,
        "papers_processed": len(abstracts),
        "embedding_dimension": args.embedding_dim,
        "vocab_size": vocab_size,
        "hidden_dim": args.hidden_dim,
        "batch_size": args.batch_size,
        "training_time_seconds": training_time
    }
    
    # Saving all outputs
    save_outputs(model, vocab_to_idx, idx_to_vocab, total_words, embeddings_data, 
                 training_log, args.output_dir)
    
    print(f"\n Training completed successfully!")
    print(f" Generated {len(embeddings_data)} embeddings")
    print(f" Final reconstruction loss: {final_loss:.4f}")


if __name__ == "__main__":
    main()