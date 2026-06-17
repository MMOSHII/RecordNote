import os
import json
import textwrap
import argparse
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.patches as patches

# --- FONT FIX ---
# Apply fonts that support extended Unicode (CJK, Thai, Telugu, etc.)
plt.rcParams['font.family'] = ['Noto Sans CJK JP', 'Noto Sans CJK SC', 'Noto Sans', 'Arial Unicode MS', 'sans-serif']

def load_transcript_vizualize(file_path):
    """Loads transcript data from a JSON file."""
    with open(file_path, 'r', encoding='utf-8') as f:
        return json.load(f)

def extract_records(data):
    """Extracts valid records into a Pandas DataFrame."""
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except json.JSONDecodeError:
            print("Error: The provided string is not valid JSON.")
            return pd.DataFrame()

    records = []
    for item in data:
        if item.get('start') is not None and item.get('end') is not None and item.get('speaker') is not None:
            records.append({
                'start': item['start'], 
                'end': item['end'], 
                'speaker': item['speaker'], 
                'text': item.get('text', '')
            })
    return pd.DataFrame(records)

def generate_timeline(df, output_path, speaker_names=None):
    """Generates and saves the timeline plot from the DataFrame."""
    if df.empty:
        print("No valid transcript data found.")
        return

    if speaker_names is None:
        speaker_names = []

    max_time = df['end'].max()
    
    # Map unique speakers to row indexes to safely handle string-based speaker IDs
    speakers = sorted(df['speaker'].unique())
    speaker_to_y = {spk: idx for idx, spk in enumerate(speakers)}
    num_speakers = len(speakers)

    calculated_width = max(15, max_time * 0.8)
    fig_width = min(calculated_width, 100) 
    fig, ax = plt.subplots(figsize=(fig_width, max(5, num_speakers * 2.0)))

    # Dynamic color palettes supporting any number of speakers
    base_colors = ['#e6f2ff', '#fff0e6', '#e6ffe6', '#f9e6ff', '#ffffe6', '#e6ffff']
    edge_colors = ['#1f77b4', '#ff7f0e', '#2ca02c', '#9467bd', '#bcbd22', '#17becf']

    # Draw a top horizontal time line
    ax.hlines(y=-0.8, xmin=0, xmax=max_time, color='black', linewidth=2, zorder=1)

    # Plot each transcript segment
    for _, row in df.iterrows():
        speaker = row['speaker']
        start = row['start']
        end = row['end']
        text = row['text']
        
        # Calculate box position
        x_pos = start
        y_pos = speaker_to_y[speaker] # Use index for math
        height = 0.7  
        
        # Determine colors dynamically using modulo arithmetic
        f_color = base_colors[y_pos % len(base_colors)]
        e_color = edge_colors[y_pos % len(edge_colors)]
        
        # Text Wrapping Logic
        ideal_wrap_width = max(15, len(text) // 3 + 1)
        wrapped_lines = textwrap.wrap(text, width=ideal_wrap_width)
        wrapped_text = "\n".join(wrapped_lines)
        
        longest_line_len = max([len(line) for line in wrapped_lines]) if wrapped_lines else 0
        estimated_text_width = longest_line_len * 0.15
        
        width = max(end - start, estimated_text_width, 1.5)
        
        # Draw the rectangle
        rect = patches.Rectangle(
            (x_pos, y_pos - height/2), width, height,
            linewidth=1.5, edgecolor=e_color,
            facecolor=f_color, zorder=2
        )
        ax.add_patch(rect)
        
        # Add text
        ax.text(
            x_pos + width/2, y_pos, wrapped_text,
            ha='center', va='center', fontsize=9, zorder=3,
            color='black'
        )
        
        # Add time ticks
        ax.vlines(x=start, ymin=-0.85, ymax=-0.75, color='black', zorder=2)
        ax.text(start, -0.9, f'{start:.1f}s', ha='center', va='bottom', fontsize=8)

    # Formatting the plot
    ax.set_xlim(-1, max_time + 2)
    ax.set_ylim(num_speakers - 0.5, -1.5) 

    # Dynamic Y Ticks and Labels
    ax.set_yticks(list(range(num_speakers)))
    yticklabels = []
    for i, spk in enumerate(speakers):
        if i < len(speaker_names):
            yticklabels.append(speaker_names[i])
        else:
            yticklabels.append(f'Speaker {spk}')
            
    ax.set_yticklabels(yticklabels, fontsize=12, fontweight='bold')

    ax.set_xlabel('Time (seconds)', fontsize=12)
    ax.set_title('Horizontal Transcript Timeline', fontsize=16, pad=30)

    ax.spines['right'].set_visible(False)
    ax.spines['bottom'].set_visible(False)
    ax.spines['top'].set_visible(False)
    
    ax.grid(axis='x', linestyle='--', alpha=0.3) 

    plt.tight_layout()
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    
    # Save with 100 DPI to further protect against memory bloat
    plt.savefig(output_path, dpi=200)
    print(f"Horizontal timeline successfully saved to: {output_path}")


def main():
    parser = argparse.ArgumentParser(description="Generate a transcript timeline chart.")
    parser.add_argument('-i', '--input', type=str, default='output/tester.json', help='Path to input JSON file.')
    parser.add_argument('-o', '--output', type=str, default='output/transcript_timeline-tester.png', help='Path to save output PNG.')
    parser.add_argument('-s', '--speakers', nargs='+', help='List of custom speaker names (e.g., -s "Alice" "Bob")')
    
    args = parser.parse_args()

    try:
        data = load_transcript_vizualize(args.input)
    except FileNotFoundError:
        print(f"Error: The input file '{args.input}' was not found.")
        return
    except json.JSONDecodeError:
        print(f"Error: The input file '{args.input}' contains invalid JSON.")
        return

    df = extract_records(data)
    generate_timeline(df, args.output, speaker_names=args.speakers)

if __name__ == "__main__":
    main()