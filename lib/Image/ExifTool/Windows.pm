#------------------------------------------------------------------------------
# File:         Windows.pm
#
# Description:  Enumerate Windows file names without losing UTF-16 surrogate pairs
#------------------------------------------------------------------------------

package Image::ExifTool::Windows;
use strict;
use vars qw($VERSION);

$VERSION = '1.00';

my ($first, $next, $close);
if ($^O eq 'MSWin32') {
    if (eval { require Win32::API; require Win32API::File }) {
        $first = Win32::API->new('KERNEL32', 'FindFirstFileW', 'PP', 'N');
        $next  = Win32::API->new('KERNEL32', 'FindNextFileW', 'NP', 'I');
        $close = Win32::API->new('KERNEL32', 'FindClose', 'N', 'I');
    }
    # Retain the old behaviour on systems without the wide API bindings.
    require Win32::FindFile unless $first and $next and $close;
}

#------------------------------------------------------------------------------
# Inputs: 0) ExifTool ref, 1) UTF-8 search pattern (including directory)
# Returns: list of matching base names in UTF-8
sub FindFiles($$)
{
    my ($et, $pattern) = @_;
    unless ($first and $next and $close) {
        return map { $_->cFileName } Win32::FindFile::FindFile($pattern);
    }
    # Both callers have already converted their arguments to UTF-8.
    local $$et{OPTIONS}{CharsetFileName} = 'UTF8';
    $pattern =~ tr(/)(\\);
    $et->EncodeFileName($pattern, 1) or die "Error encoding search pattern\n";
    # WIN32_FIND_DATAW: 11 DWORDs, then WCHAR cFileName[260], cAlternateFileName[14]
    my $data = "\0" x 592;
    my $handle = $first->Call($pattern, $data);
    return () if $handle == -1;
    my @names;
    eval {
        do {
            my ($name) = $data =~ /^.{44}((?:..)*?)\0\0/s;
            push @names, $et->Decode($name, 'UTF16', 'II', 'UTF8');
        } while ($next->Call($handle, $data));
        die "Error reading directory: $^E\n" unless Win32::GetLastError() == 18; # ERROR_NO_MORE_FILES
    };
    my $err = $@;
    $close->Call($handle);
    die $err if $err;
    return @names;
}

#------------------------------------------------------------------------------
# Match '?' against one Windows UTF-16 code unit, not one UTF-8 byte.
# Used only for wildcard matching, never for file access or display.
sub MatchName($$)
{
    my ($et, $name) = @_;
    return $name unless $name =~ /[\x80-\xff]/;
    return join '', map { chr } unpack('v*', $et->Decode($name, 'UTF8', undef, 'UTF16', 'II'));
}

1;
